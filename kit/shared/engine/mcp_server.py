#!/usr/bin/env python3
"""
Zero-Dependency Model Context Protocol (MCP) Server for SDLC Context Engine.
Communicates via JSON-RPC 2.0 over Stdio with IDE clients (Claude Code, Cursor).

Hardened against the 6 Production Pitfalls:
1. Concurrency: 10s busy timeout, WAL autocheckpoint, atomic short-lived transactions.
2. Stateless: Zero in-memory business state; queries directly from SQLite on every call.
3. Zero-Dependency: 100% Python standard library (no pip packages).
4. Chunky Tools: Exactly 6 high-level consolidated tools (~380 tokens vs 4,000 tokens).
5. Stdio Protection: sys.stdout redirected to sys.stderr; only valid JSON-RPC goes to raw stdout.
   Zombie prevention: Clean exit on EOF, SIGINT, SIGTERM.
6. Clean Architecture: Reuses Domain Services (SDLCServices, SDLCStateMachine, SDLCFlexibleEngine).
"""

import os
import sys
import json
import signal
import re
import time
from typing import Dict, Any, Optional

# Reserve clean raw stdout for JSON-RPC ONLY
RAW_STDOUT = sys.__stdout__
# Redirect sys.stdout to sys.stderr to prevent rogue print() from polluting MCP channel
sys.stdout = sys.stderr

ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

try:
    from .db import get_connection, init_db, resolve_db_path, DEFAULT_DB_PATH
    from .state_machine import SDLCStateMachine, StateMachineException
    from .flexible import SDLCFlexibleEngine, FlexibleEngineException
    from .services import SDLCServices, SDLCServiceException
    from .telemetry import emit_otel_span, KIT_VERSION
except ImportError:
    from db import get_connection, init_db, resolve_db_path, DEFAULT_DB_PATH
    from state_machine import SDLCStateMachine, StateMachineException
    from flexible import SDLCFlexibleEngine, FlexibleEngineException
    from services import SDLCServices, SDLCServiceException
    from telemetry import emit_otel_span, KIT_VERSION


def log_debug(msg: str):
    sys.stderr.write(f"[sdlc-mcp] {msg}\n")
    sys.stderr.flush()


def get_db(db_path: Optional[str] = None):
    target = db_path or resolve_db_path()
    if not (os.path.exists(target) and os.path.getsize(target) > 0):
        return init_db(target)
    return get_connection(target)


# =============================================================================
# 8 CHUNKY TOOL DEFINITIONS (Model Context Protocol Schema — Static Prefix)
# =============================================================================
TOOLS = [
    {
        "name": "sdlc_manage_lifecycle",
        "description": (
            "Orchestrate the SDLC state machine across phases S1-S6 in SQLite. "
            "Supports initializing changes (default model_tier='frontier-lean'), inspecting or passing deterministic quality gates, "
            "recording blockers, and reporting unattended runtime/environment problems via 'report_harness_problem'. "
            "Fails closed with explicit invariant violations if prerequisite gates or schemas are incomplete."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "init", "get", "list", "status", "transition", "scope",
                        "model_tier", "gate_inspect", "gate_pass", "advance_gate", "gate_block",
                        "record_handoff", "report_harness_problem", "list_incidents"
                    ],
                    "description": "Lifecycle action. Prefer 'advance_gate' (fail-closed inspect + pass + auto-transition in 1 call) after gate approval."
                },
                "change_id": {"type": "string", "description": "Target Change ID (e.g. chg-user-auth)."},
                "slug": {"type": "string", "description": "Short kebab-case slug name for change (for init)."},
                "work_type": {"type": "string", "default": "feature", "description": "Work type (feature/cr/rebuild/bugfix/hotfix/spike/tech-debt)."},
                "rigor": {"type": "string", "default": "lite", "description": "Rigor mode (lite/full)."},
                "model_tier": {"type": "string", "default": "frontier-lean", "enum": ["frontier-lean", "mid-tier-structured"], "description": "Capability-matched harness tier."},
                "phase": {"type": "string", "description": "Target phase (S1, S2, S3, S4, S5, S6)."},
                "gate_name": {"type": "string", "description": "Gate name to inspect, pass, or advance (SPEC_LOCK, DESIGN_REVIEW, BUILD, QA, RELEASE)."},
                "auto_transition": {"type": "boolean", "default": True, "description": "For advance_gate: auto-transition to canonical next phase (default true)."},
                "approver": {"type": "string", "default": "orchestrator", "description": "Approver role or human identifier."},
                "reason": {"type": "string", "description": "Reason for transition, scope escalation, force-pass, or problem detail."},
                "category": {"type": "string", "description": "Incident category for report_harness_problem (ENV_BROKEN, TOOL_HANG, MISSING_CREDENTIAL, HOOK_FALSE_POSITIVE, LOOP_LIMIT_REACHED)."},
                "actor_role": {"type": "string", "description": "Calling role name for telemetry and incident attribution."},
                "handoff": {
                    "type": "object",
                    "description": "Structured inter-phase handoff for record_handoff: {from_phase, to_phase, author_role, key_decisions[], risky_areas[], reading_order[], file_summaries{path: summary}}.",
                    "properties": {
                        "from_phase": {"type": "string"},
                        "to_phase": {"type": "string"},
                        "author_role": {"type": "string"},
                        "key_decisions": {"type": "array", "items": {"type": "string"}},
                        "risky_areas": {"type": "array", "items": {"type": "string"}},
                        "reading_order": {"type": "array", "items": {"type": "string"}},
                        "file_summaries": {"type": "object"},
                        "contentious_points": {"type": "array", "items": {"type": "string"}},
                        "implicit_assumptions": {"type": "array", "items": {"type": "string"}}
                    }
                },
                "limit": {"type": "integer", "default": 20, "description": "Max changes to return for list action."}
            },
            "required": ["action"]
        }
    },
    {
        "name": "sdlc_record_spec_bundle",
        "description": (
            "Persist S1/S2 Analyst functional specifications atomically into SQLite. "
            "Batch-inserts testable GIVEN/WHEN/THEN acceptance criteria, concrete domain edge cases, "
            "clarification questions (budget max 5), and conditional STRIDE threats, or locks S2 specs. "
            "Rejects spec lock if any requirement remains tagged UNCLEAR or MISSING."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["record_bundle", "add_requirements", "add_edge_cases", "commit_spec_lock", "record_clarification", "add_threat", "record_handoff"],
                    "description": "Spec action. Prefer 'record_bundle' to persist requirements + edge_cases + threats + handoff + lock in 1 atomic call."
                },
                "change_id": {"type": "string", "description": "Target Change ID."},
                "requirements": {
                    "type": "array",
                    "description": "Array of AC objects: [{'req_id': 'AC-001', 'title': '...', 'gwt': 'GIVEN... WHEN... THEN...', 'tag': 'CONFIRMED'}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "req_id": {"type": "string"},
                            "title": {"type": "string"},
                            "gwt": {"type": "string"},
                            "tag": {"type": "string", "enum": ["CONFIRMED", "ASSUMED", "UNCLEAR", "MISSING"]},
                            "priority": {"type": "string"}
                        },
                        "required": ["req_id", "title"]
                    }
                },
                "edge_cases": {
                    "type": "array",
                    "description": "Array of edge case objects: [{'category': 'boundary', 'scenario': '...', 'expected': '...', 'mapped_ac': 'AC-001'}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "category": {"type": "string"},
                            "scenario": {"type": "string"},
                            "expected": {"type": "string"},
                            "mapped_ac": {"type": "string"}
                        },
                        "required": ["scenario"]
                    }
                },
                "scope": {"type": "string", "default": "standard", "description": "S2 scope (standard or tiny)."},
                "question": {"type": "string", "description": "Question text for clarification."},
                "answer": {"type": "string", "description": "Recommended default option or user answer."},
                "threat_id": {"type": "string", "description": "STRIDE threat ID."},
                "category": {"type": "string", "description": "STRIDE category (Spoofing, Tampering, Repudiation, Information_Disclosure, Denial_of_Service, Elevation_of_Privilege)."},
                "description": {"type": "string", "description": "Concrete threat scenario description."},
                "mitigation": {"type": "string", "description": "Mitigation strategy for the threat."},
                "mapped_ac": {"type": "string", "description": "Optional mapped AC ID (e.g. AC-001)."},
                "threats": {
                    "type": "array",
                    "description": "Array of STRIDE threat objects for record_bundle: [{'threat_id', 'category', 'description', 'mitigation', 'mapped_ac'}].",
                    "items": {"type": "object"}
                },
                "clarifications": {
                    "type": "array",
                    "description": "Array of clarification objects for record_bundle: [{'question', 'impact', 'answer'}].",
                    "items": {"type": "object"}
                },
                "commit_spec_lock": {"type": "boolean", "default": True, "description": "For record_bundle: lock S2 spec atomically (default true)."},
                "handoff": {
                    "type": "object",
                    "description": "Optional S2->S3 handoff ({reading_order[], file_summaries{path: summary}, key_decisions[], risky_areas[]}) saved with record_bundle, commit_spec_lock, or record_handoff."
                }
            },
            "required": ["change_id"]
        }
    },
    {
        "name": "sdlc_record_design_bundle",
        "description": (
            "Persist S3 Architect technical design artifacts atomically in a single call. "
            "Records Architecture Decision Records (ADRs with >=2 options), database schemas, API endpoints, "
            "components, AC-traced implementation tasks, and freezes the Generator-Evaluator Sprint Contract. "
            "Eliminates multi-process shell overhead during S3 technical design."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string", "description": "Target Change ID."},
                "adrs": {
                    "type": "array",
                    "description": "Array of ADR objects: [{'adr_id': 'ADR-01', 'title': '...', 'context': '...', 'options': ['A', 'B'], 'chosen': 'A', 'rationale': '...'}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "adr_id": {"type": "string"},
                            "title": {"type": "string"},
                            "context": {"type": "string"},
                            "options": {"type": "array", "items": {"type": "string"}},
                            "chosen": {"type": "string"},
                            "rationale": {"type": "string"}
                        },
                        "required": ["adr_id", "title", "chosen"]
                    }
                },
                "schemas": {
                    "type": "array",
                    "description": "Array of schema objects: [{'table_name': 'users', 'columns': [{'name': 'id', 'type': 'uuid'}], 'indexes': [], 'migration_notes': '...'}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "table_name": {"type": "string"},
                            "columns": {"type": "array", "items": {"type": "object"}},
                            "indexes": {"type": "array"},
                            "migration_notes": {"type": "string"}
                        },
                        "required": ["table_name"]
                    }
                },
                "endpoints": {
                    "type": "array",
                    "description": "HTTP REST API endpoints only (omit for client-only/UI features — use 'components' instead): [{'method': 'POST', 'path': '/api/v1/users', 'request_schema': {}, 'response_schema': {}, 'error_codes': ['400', '409']}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                            "path": {"type": "string"},
                            "request_schema": {"type": "object"},
                            "response_schema": {"type": "object"},
                            "error_codes": {"type": "array", "items": {"type": "string"}}
                        },
                        "required": ["method", "path"]
                    }
                },
                "components": {
                    "type": "array",
                    "description": "Optional array of architecture components: [{'component_id': 'COMP-01', 'name': 'AuthService', 'layer': 'application', 'responsibility': '...', 'dependencies': []}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "component_id": {"type": "string"},
                            "name": {"type": "string"},
                            "layer": {"type": "string", "enum": ["shared", "domain", "application", "interface", "middleware"], "default": "application"},
                            "responsibility": {"type": "string"},
                            "dependencies": {"type": "array", "items": {"type": "string"}}
                        },
                        "required": ["component_id", "name"]
                    }
                },
                "tasks": {
                    "type": "array",
                    "description": "Ordered task graph (prefer 3-5 cohesive vertical slices, max 5 for standard): [{'task_id': 'T1', 'order': 1, 'title': '...', 'file': 'src/...', 'acs': ['AC-001'], 'depends': [], 'is_checkpoint': false}]",
                    "items": {
                        "type": "object",
                        "properties": {
                            "task_id": {"type": "string"},
                            "order": {"type": "integer"},
                            "title": {"type": "string"},
                            "file": {"type": "string"},
                            "acs": {"type": "array", "items": {"type": "string"}},
                            "depends": {"type": "array", "items": {"type": "string"}},
                            "is_checkpoint": {"type": "boolean"}
                        },
                        "required": ["task_id", "title"]
                    }
                },
                "lock_sprint_contract": {
                    "type": "boolean",
                    "default": True,
                    "description": "Automatically freeze the ATDD Sprint Contract upon recording tasks."
                },
                "verification_commands": {
                    "type": "array",
                    "description": "Exact test/lint commands to embed in the Sprint Contract.",
                    "items": {"type": "string"}
                },
                "handoff": {
                    "type": "object",
                    "description": "Recommended S3->S4 handoff to prevent cross-agent duplicate reads: {reading_order: ['src/App.tsx:1-80'], file_summaries: {'src/App.tsx': 'Root layout & workbench wiring'}, key_decisions: [...], risky_areas: [...]}",
                    "properties": {
                        "reading_order": {"type": "array", "items": {"type": "string"}},
                        "file_summaries": {"type": "object"},
                        "key_decisions": {"type": "array", "items": {"type": "string"}},
                        "risky_areas": {"type": "array", "items": {"type": "string"}},
                        "contentious_points": {"type": "array", "items": {"type": "string"}},
                        "implicit_assumptions": {"type": "array", "items": {"type": "string"}}
                    }
                }
            },
            "required": ["change_id"]
        }
    },
    {
        "name": "sdlc_get_work_context",
        "description": (
            "Retrieve consolidated S4 Developer work context in a single deterministic query. "
            "Returns the next ready task, mapped AC specifications, ADRs, schemas, endpoints, Layer-4 memory digest, "
            "frozen Sprint Contract, and a 4-line end-of-context Recitation block. "
            "Strips volatile timestamps by default to maximize KV-Cache hit rate."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string", "description": "Target Change ID."},
                "task_id": {"type": "string", "description": "Optional specific Task ID (defaults to next ready TODO task)."},
                "include_timestamps": {"type": "boolean", "default": False, "description": "Include volatile DB timestamps (default false for KV-Cache stability)."},
                "response_format": {"type": "string", "default": "concise", "enum": ["concise", "detailed"], "description": "Defaults to 'concise' to trim verbose fields and save ~2/3 context tokens; pass 'detailed' for full payloads."}
            },
            "required": ["change_id"]
        }
    },
    {
        "name": "sdlc_submit_task_result",
        "description": (
            "Start, list, or complete S4 implementation tasks with verified test execution proof. "
            "Completion strictly requires exit_code == 0 and a real test command (never 'manual' or empty); "
            "when proof_id from `bin/sdlc-test-run` is supplied, cryptographically verifies the HMAC execution record in SQLite. "
            "Prevents LLM Self-Evaluation Bias by rejecting unverified self-declared completions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["start", "complete", "complete_batch", "list"],
                    "description": "Task lifecycle action. Use 'complete_batch' with task_ids[] when one verified bin/sdlc-test-run proof covers multiple cohesive tasks."
                },
                "change_id": {"type": "string", "description": "Target Change ID."},
                "task_id": {"type": "string", "description": "Target Task ID (for start/complete)."},
                "task_ids": {"type": "array", "items": {"type": "string"}, "description": "Ordered list of Task IDs to complete atomically with a single verified proof_id (for complete_batch)."},
                "test_cmd": {"type": "string", "description": "Actual test command executed (prohibits 'manual' or empty)."},
                "test_output": {"type": "string", "description": "Compact test summary or log path from bin/sdlc-test-run."},
                "exit_code": {"type": "integer", "description": "Actual process exit code (must be 0 to complete)."},
                "proof_id": {"type": "string", "description": "Deterministic proof ID (PRF-...) emitted by bin/sdlc-test-run."},
                "handoff": {"type": "object", "description": "Optional S4->S5 handoff ({reading_order[], file_summaries{}, key_decisions[], risky_areas[]}) saved atomically on complete/complete_batch."}
            },
            "required": ["action", "change_id"]
        }
    },
    {
        "name": "sdlc_audit_and_verify",
        "description": (
            "Execute S5 QA triangulation audit, test scenario tracking, defect lifecycle, and GO/NO-GO verification. "
            "Supports consolidated audit context retrieval, batch scenario/run recording, bug filing, hollow test flagging, "
            "and bug-fix submission with Forward/Reverse (REGRESSION_RED + REGRESSION_GREEN) proof IDs. "
            "Blocks GO sign-off if Critical/High bugs or hollow tests remain open."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "inspect_audit_context", "submit_audit_bundle", "verification_matrix", "create_scenarios_batch",
                        "record_tests_batch", "report_bug", "submit_bug_fix", "retest_bug",
                        "record_hollow_test", "record_verification"
                    ],
                    "description": "QA action. Prefer 'submit_audit_bundle' to persist scenarios + test_runs + bugs + verification + QA gate inspect in 1 atomic call."
                },
                "change_id": {"type": "string", "description": "Target Change ID."},
                "scenarios": {"type": "array", "description": "Array of scenario objects.", "items": {"type": "object"}},
                "test_runs": {"type": "array", "description": "Array of test run results [{'scenario_id': 'TC-01', 'status': 'PASS'}].", "items": {"type": "object"}},
                "bugs": {"type": "array", "description": "Array of bug objects for submit_audit_bundle: [{'bug_id', 'severity', 'classification', 'rca_phase', 'title', 'repro'}].", "items": {"type": "object"}},
                "hollow_tests": {"type": "array", "description": "Array of hollow test objects for submit_audit_bundle: [{'test_file', 'hollow_type', 'description'}].", "items": {"type": "object"}},
                "verification": {"type": "object", "description": "Verification verdict object for submit_audit_bundle: {'scope': 'module|full', 'total': N, 'passed': N, 'failed': N, 'coverage': 0.0, 'verdict': 'GO|NO-GO', 'notes': '...'}."},
                "bug_id": {"type": "string", "description": "Bug identifier (e.g. BUG-01)."},
                "severity": {"type": "string", "default": "MEDIUM", "enum": ["CRITICAL", "HIGH", "MEDIUM", "LOW"]},
                "classification": {"type": "string", "default": "LOGIC-BUG", "enum": ["AI-DETECTABLE", "LOGIC-BUG", "EDGE-CASE", "SPEC-UNCLEAR"]},
                "rca_phase": {"type": "string", "default": "S4", "enum": ["S2", "S3", "S4"]},
                "title": {"type": "string", "description": "Title or bug summary."},
                "repro": {"type": "string", "description": "Reproduction steps or diff summary."},
                "regression_test_name": {"type": "string", "description": "Regression test name for submit_bug_fix."},
                "red_proof_id": {"type": "string", "description": "REGRESSION_RED proof_id proving test failed before fix."},
                "green_proof_id": {"type": "string", "description": "REGRESSION_GREEN proof_id proving test passed after fix."},
                "test_file": {"type": "string", "description": "Test file path for record_hollow_test."},
                "hollow_type": {"type": "string", "enum": ["H1_NO_ASSERT", "H2_ALWAYS_TRUE", "H3_MOCK_EVERYTHING", "H4_UNCHECKED_MUTATION", "H5_IGNORED_PROMISE"]},
                "verdict": {"type": "string", "default": "GO", "enum": ["GO", "NO_GO", "PASS", "FAIL"]},
                "coverage": {"type": "number", "default": 0.0, "description": "Total test coverage percentage."},
                "response_format": {"type": "string", "default": "detailed", "enum": ["concise", "detailed"], "description": "Use 'concise' to trim verbose fields and save context tokens."}
            },
            "required": ["action", "change_id"]
        }
    },
    {
        "name": "sdlc_flex_patch",
        "description": (
            "Apply surgical in-flight amendments when new domain facts or technical blockers emerge mid-pipeline. "
            "Supports patching or deprecating requirements, superseding ADRs, splitting tasks, previewing blast radius, "
            "and marking approved known issues without resetting the change lifecycle."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["patch_req", "deprecate_req", "supersede_adr", "split_task", "preview_impact", "override", "qa_mark_known_issue"],
                    "description": "Flex patch action."
                },
                "change_id": {"type": "string", "description": "Target Change ID."},
                "item_id": {"type": "string", "description": "Target ID (req_id, adr_id, task_id, or bug_id)."},
                "title": {"type": "string", "description": "New title, decision text, or replacement."},
                "reason": {"type": "string", "default": "Manual patch", "description": "Justification for hot patch."},
                "subtasks": {"type": "array", "description": "Subtask definitions for task split.", "items": {"type": "object"}},
                "approver": {"type": "string", "default": "tech-lead", "description": "Approving entity."}
            },
            "required": ["action", "change_id", "item_id"]
        }
    },
    {
        "name": "sdlc_inspect_query",
        "description": (
            "Read-only FTS5 search, table inspection, 4-layer memory Dreaming, and raw-trace evolution analyzer. "
            "Searches indexed project knowledge, decisions, glossary, cross-spec bridges, or queries allowed SQLite tables "
            "with strict SQL-injection and mutation guards. Also triggers offline 'memory_dream' and 'evolve_analyze'."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "search_knowledge",
                        "search_decisions",
                        "lookup_glossary",
                        "query_table",
                        "query_bridge",
                        "safe_sql",
                        "memory_digest",
                        "memory_dream",
                        "evolve_analyze"
                    ],
                    "description": "Inspection or maintenance action to perform."
                },
                "query": {"type": "string", "description": "Search term, role name (for memory_digest), feedback (for evolve_analyze), or SELECT SQL (for safe_sql)."},
                "topic": {"type": "string", "description": "Optional topic filter for search_knowledge."},
                "change_id": {"type": "string", "description": "Optional change ID to scope queries or evolve_analyze."},
                "term": {"type": "string", "description": "Glossary term to look up."},
                "table": {"type": "string", "description": "Target table name for query_table. Common tables: spec_requirements, spec_edge_cases, spec_stride_threats (alias: spec_threats), spec_clarifications, decision_ledger (alias: adrs), design_schemas, design_endpoints, design_components, task_graph, phase_handoff, qa_bugs, qa_test_scenarios, qa_hollow_tests, qa_verifications, sprint_contracts, test_execution_proofs, project_knowledge."},
                "filters": {"type": "object", "description": "Key-value equality filters for query_table."},
                "limit": {"type": "integer", "default": 50, "description": "Maximum number of rows to return (default 50, max 100)."},
                "response_format": {"type": "string", "default": "concise", "enum": ["concise", "detailed"], "description": "Defaults to 'concise' to save ~2/3 context tokens; pass 'detailed' for full rows."}
            },
            "required": ["action"]
        }
    }
]



# =============================================================================
# TOOL EXECUTION DISPATCHER (Clean Delegation to Domain Services)
# =============================================================================
def _dispatch_tool_inner(name: str, args: Dict[str, Any]) -> Any:
    conn = get_db()
    try:
        sm = SDLCStateMachine(conn)
        flex = SDLCFlexibleEngine(conn)
        srv = SDLCServices(conn)

        change_id = args.get("change_id")

        if name == "sdlc_manage_lifecycle":
            action = args["action"]
            if action == "init":
                return sm.change_init(
                    slug=args.get("slug", "feature"),
                    work_type=args.get("work_type", "feature"),
                    rigor=args.get("rigor", "lite"),
                    change_id=change_id,
                    model_tier=args.get("model_tier", "frontier-lean"),
                )
            elif action == "get":
                return sm.change_get_state(change_id)
            elif action == "list":
                limit = int(args.get("limit", 20))
                return sm.change_list(limit=limit)
            elif action == "status":
                return sm.change_status_report(change_id)
            elif action == "transition":
                return sm.change_transition_phase(change_id, args.get("phase"))
            elif action == "scope":
                return sm.change_escalate_scope(change_id, args.get("scope", "standard"), args.get("reason", ""))
            elif action == "model_tier":
                return sm.change_set_model_tier(change_id, args.get("model_tier", "frontier-lean"))
            elif action == "gate_inspect":
                return sm.gate_inspect(change_id, args.get("gate_name", "SPEC_LOCK"))
            elif action == "gate_pass":
                return sm.gate_attempt_pass(change_id, args.get("gate_name"), args.get("approver", "orchestrator"), args.get("reason"))
            elif action == "advance_gate":
                return sm.gate_advance(
                    change_id=change_id,
                    gate_name=args.get("gate_name"),
                    approver=args.get("approver", "orchestrator"),
                    force_reason=args.get("reason"),
                    next_phase=args.get("phase"),
                    auto_transition=bool(args.get("auto_transition", True)),
                )
            elif action == "gate_block":
                return sm.gate_record_blocker(change_id, args.get("gate_name"), "BLOCKER", args.get("reason", ""))
            elif action == "record_handoff":
                ho = args.get("handoff") or {}
                if not isinstance(ho, dict):
                    raise ValueError("'handoff' must be an object with reading_order/file_summaries/key_decisions/risky_areas.")
                return srv.handoff_create(
                    change_id=change_id,
                    from_phase=ho.get("from_phase") or args.get("phase") or "S3",
                    to_phase=ho.get("to_phase") or "S4",
                    author_role=ho.get("author_role") or args.get("actor_role") or "orchestrator",
                    key_decisions=ho.get("key_decisions") or [],
                    risky_areas=ho.get("risky_areas") or [],
                    reading_order=ho.get("reading_order") or [],
                    contentious_points=ho.get("contentious_points"),
                    implicit_assumptions=ho.get("implicit_assumptions"),
                    file_summaries=ho.get("file_summaries"),
                )
            elif action == "report_harness_problem":
                return sm.report_harness_problem(
                    actor_role=args.get("actor_role") or args.get("approver", "orchestrator"),
                    category=args.get("category", "ENV_BROKEN"),
                    detail=args.get("reason", ""),
                    change_id=change_id,
                    phase=args.get("phase"),
                )
            elif action == "list_incidents":
                return sm.list_harness_incidents(change_id=change_id)
            raise ValueError(f"Unknown lifecycle action: {action}")

        elif name == "sdlc_record_spec_bundle":
            action = args.get("action")
            if not action:
                bundle_keys = sum(1 for k in ("requirements", "edge_cases", "threats", "clarifications", "handoff") if k in args)
                if bundle_keys >= 2 or "commit_spec_lock" in args or "threats" in args:
                    action = "record_bundle"
                elif "requirements" in args:
                    action = "add_requirements"
                elif "edge_cases" in args:
                    action = "add_edge_cases"
                else:
                    action = "record_bundle"
            if action == "record_bundle":
                return srv.spec_record_bundle(
                    change_id=change_id,
                    requirements=args.get("requirements"),
                    edge_cases=args.get("edge_cases"),
                    threats=args.get("threats"),
                    clarifications=args.get("clarifications"),
                    scope=args.get("scope", "standard"),
                    commit_spec_lock=bool(args.get("commit_spec_lock", True)),
                    handoff=args.get("handoff"),
                )
            elif action == "add_requirements":
                return srv.spec_add_requirements_batch(change_id, args.get("requirements", []))
            elif action == "add_edge_cases":
                return srv.spec_add_edge_cases_batch(change_id, args.get("edge_cases", []))
            elif action == "commit_spec_lock":
                lock_res = srv.spec_commit_spec_lock(change_id, args.get("scope", "standard"))
                ho = args.get("handoff")
                if ho and isinstance(ho, dict):
                    srv.handoff_create(
                        change_id=change_id,
                        from_phase=ho.get("from_phase", "S2"),
                        to_phase=ho.get("to_phase", "S3"),
                        author_role=ho.get("author_role", "analyst"),
                        key_decisions=ho.get("key_decisions") or [],
                        risky_areas=ho.get("risky_areas") or [],
                        reading_order=ho.get("reading_order") or [],
                        contentious_points=ho.get("contentious_points"),
                        implicit_assumptions=ho.get("implicit_assumptions"),
                        file_summaries=ho.get("file_summaries"),
                    )
                    lock_res["handoff_recorded"] = True
                return lock_res
            elif action == "record_handoff":
                ho = args.get("handoff") or {}
                return srv.handoff_create(
                    change_id=change_id,
                    from_phase=ho.get("from_phase", "S2"),
                    to_phase=ho.get("to_phase", "S3"),
                    author_role=ho.get("author_role", "analyst"),
                    key_decisions=ho.get("key_decisions") or [],
                    risky_areas=ho.get("risky_areas") or [],
                    reading_order=ho.get("reading_order") or [],
                    contentious_points=ho.get("contentious_points"),
                    implicit_assumptions=ho.get("implicit_assumptions"),
                    file_summaries=ho.get("file_summaries"),
                )
            elif action == "record_clarification":
                return srv.spec_record_clarification(
                    change_id,
                    args.get("question", ""),
                    args.get("impact", "Architecture"),
                    args.get("answer", args.get("proposed_guess", ""))
                )
            elif action == "add_threat":
                return srv.spec_add_stride_threat(
                    threat_id=args.get("threat_id", "T-01"),
                    change_id=change_id,
                    category=args.get("category", "Spoofing"),
                    description=args.get("description", args.get("scenario", args.get("desc", "Security threat"))),
                    mitigation_strategy=args.get("mitigation", args.get("mitigation_strategy", "Mitigation")),
                    mapped_ac_id=args.get("mapped_ac_id", args.get("mapped_ac"))
                )
            raise ValueError(f"Unknown spec action: {action}")

        elif name == "sdlc_record_design_bundle":
            return srv.design_record_bundle(
                change_id=change_id,
                adrs=args.get("adrs"),
                schemas=args.get("schemas"),
                endpoints=args.get("endpoints"),
                components=args.get("components"),
                tasks=args.get("tasks"),
                lock_sprint_contract=bool(args.get("lock_sprint_contract", True)),
                verification_commands=args.get("verification_commands"),
                handoff=args.get("handoff"),
            )

        elif name == "sdlc_get_work_context":
            return srv.task_inspect_work_context(
                change_id,
                args.get("task_id"),
                include_timestamps=bool(args.get("include_timestamps", False)),
            )

        elif name == "sdlc_submit_task_result":
            action = args["action"]
            task_id = args.get("task_id")
            if action == "start":
                return sm.task_start(change_id, task_id)
            elif action == "complete":
                if "exit_code" not in args:
                    raise StateMachineException(
                        "Missing explicit 'exit_code'. Run tests via `bin/sdlc-test-run` and pass real exit_code + proof_id."
                    )
                res = sm.task_complete(
                    change_id,
                    task_id,
                    args.get("test_cmd", ""),
                    args.get("test_output", ""),
                    int(args["exit_code"]),
                    proof_id=args.get("proof_id"),
                )
                ho = args.get("handoff")
                if ho and isinstance(ho, dict):
                    srv.handoff_create(
                        change_id=change_id,
                        from_phase=ho.get("from_phase", "S4"),
                        to_phase=ho.get("to_phase", "S5"),
                        author_role=ho.get("author_role", "developer"),
                        key_decisions=ho.get("key_decisions") or [],
                        risky_areas=ho.get("risky_areas") or [],
                        reading_order=ho.get("reading_order") or [],
                        contentious_points=ho.get("contentious_points"),
                        implicit_assumptions=ho.get("implicit_assumptions"),
                        file_summaries=ho.get("file_summaries"),
                    )
                    res["handoff_recorded"] = True
                return res
            elif action == "complete_batch":
                if "exit_code" not in args:
                    raise StateMachineException(
                        "Missing explicit 'exit_code'. Run tests via `bin/sdlc-test-run` and pass real exit_code + proof_id."
                    )
                res = sm.task_complete_batch(
                    change_id,
                    args.get("task_ids") or [],
                    args.get("test_cmd", ""),
                    args.get("test_output", ""),
                    int(args["exit_code"]),
                    proof_id=args.get("proof_id"),
                )
                ho = args.get("handoff")
                if ho and isinstance(ho, dict):
                    srv.handoff_create(
                        change_id=change_id,
                        from_phase=ho.get("from_phase", "S4"),
                        to_phase=ho.get("to_phase", "S5"),
                        author_role=ho.get("author_role", "developer"),
                        key_decisions=ho.get("key_decisions") or [],
                        risky_areas=ho.get("risky_areas") or [],
                        reading_order=ho.get("reading_order") or [],
                        contentious_points=ho.get("contentious_points"),
                        implicit_assumptions=ho.get("implicit_assumptions"),
                        file_summaries=ho.get("file_summaries"),
                    )
                    res["handoff_recorded"] = True
                return res
            elif action == "list":
                return srv.task_list_all(change_id)
            raise ValueError(f"Unknown task action: {action}")

        elif name == "sdlc_audit_and_verify":
            action = args.get("action")
            if not action:
                bundle_keys = sum(1 for k in ("scenarios", "test_runs", "bugs", "hollow_tests", "verification") if k in args)
                if "verification" in args or bundle_keys >= 2:
                    action = "submit_audit_bundle"
                elif "scenarios" in args:
                    action = "create_scenarios_batch"
                elif "test_runs" in args:
                    action = "record_tests_batch"
                elif "red_proof_id" in args or "green_proof_id" in args:
                    action = "submit_bug_fix"
                elif "hollow_type" in args:
                    action = "record_hollow_test"
                elif "verdict" in args and "bug_id" in args:
                    action = "retest_bug"
                elif "verdict" in args:
                    action = "record_verification"
                elif "bug_id" in args and "title" in args:
                    action = "report_bug"
                else:
                    raise ValueError(
                        "Missing required 'action' for sdlc_audit_and_verify. "
                        "Valid actions: inspect_audit_context, submit_audit_bundle, verification_matrix, create_scenarios_batch, "
                        "record_tests_batch, report_bug, submit_bug_fix, retest_bug, record_hollow_test, record_verification."
                    )
            if action == "inspect_audit_context":
                return srv.qa_inspect_audit_context(change_id)
            elif action == "submit_audit_bundle":
                return srv.qa_submit_audit_bundle(
                    change_id=change_id,
                    scenarios=args.get("scenarios"),
                    test_runs=args.get("test_runs"),
                    bugs=args.get("bugs"),
                    hollow_tests=args.get("hollow_tests"),
                    verification=args.get("verification"),
                )
            elif action == "verification_matrix":
                return srv.qa_get_verification_matrix(change_id)
            elif action == "create_scenarios_batch":
                return srv.qa_create_scenarios_batch(change_id, args.get("scenarios", []))
            elif action == "record_tests_batch":
                return srv.qa_record_tests_batch(change_id, args.get("test_runs", []))
            elif action == "report_bug":
                raw_cls = str(args.get("classification", "LOGIC-BUG")).upper().strip()
                norm_cls = "LOGIC-BUG" if raw_cls == "LOGIC" else raw_cls
                return srv.qa_report_bug(
                    change_id,
                    args.get("bug_id", "BUG-01"),
                    args.get("severity", "MEDIUM"),
                    norm_cls,
                    args.get("rca_phase", "S4"),
                    args.get("title", "Bug"),
                    args.get("repro", args.get("steps", ""))
                )
            elif action == "submit_bug_fix":
                return sm.bug_submit_fix(
                    change_id=change_id,
                    bug_id=args.get("bug_id", "BUG-01"),
                    fix_commit_or_diff=args.get("repro", "fix applied"),
                    regression_test_name=args.get("regression_test_name", ""),
                    red_proof_id=args.get("red_proof_id"),
                    green_proof_id=args.get("green_proof_id"),
                )
            elif action == "retest_bug":
                return sm.bug_retest(
                    change_id=change_id,
                    bug_id=args.get("bug_id", "BUG-01"),
                    verdict=args.get("verdict", "PASS"),
                    qa_notes=args.get("repro", ""),
                )
            elif action == "record_hollow_test":
                return srv.qa_record_hollow_test(
                    change_id=change_id,
                    test_file=args.get("test_file", ""),
                    hollow_type=args.get("hollow_type", "H1_NO_ASSERT"),
                    desc=args.get("title", "Hollow test detected"),
                )
            elif action == "record_verification":
                raw_verdict = args.get("verdict", "GO")
                norm_verdict = "NO-GO" if raw_verdict == "NO_GO" else raw_verdict
                return srv.qa_record_verification(
                    change_id,
                    scope=args.get("scope", "module"),
                    total=int(args.get("total", 0)),
                    passed=int(args.get("passed", 0)),
                    failed=int(args.get("failed", 0)),
                    coverage=float(args.get("coverage", 0.0)),
                    verdict=norm_verdict,
                    notes=args.get("notes", args.get("title", ""))
                )
            raise ValueError(f"Unknown qa action: {action}")

        elif name == "sdlc_flex_patch":
            action = args["action"]
            item_id = args.get("item_id")
            if action == "patch_req":
                return flex.flex_patch_requirement(change_id, item_id, {"title": args.get("title")}, args.get("reason", "Hot patch"))
            elif action == "deprecate_req":
                return flex.flex_deprecate_requirement(change_id, item_id, args.get("reason", "Deprecated"))
            elif action == "supersede_adr":
                return flex.flex_supersede_decision(change_id, item_id, args.get("title", "Superseded"), args.get("reason", "Superseded"))
            elif action == "split_task":
                return flex.flex_split_task(change_id, item_id, args.get("subtasks", []), args.get("reason", "Task split"))
            elif action == "preview_impact":
                return flex.flex_amendment_preview_impact(change_id, "requirement", item_id)
            elif action == "override":
                return flex.flex_break_glass_override(change_id, item_id, "OVERRIDE_RULE", args.get("reason", "Emergency override"), args.get("approver", "tech-lead"))
            elif action == "qa_mark_known_issue":
                return flex.flex_qa_mark_known_issue(change_id, item_id, args.get("reason", "Approved known issue"), args.get("approver", "tech-lead"))
            raise ValueError(f"Unknown flex action: {action}")

        elif name == "sdlc_inspect_query":
            action = args["action"]
            limit = min(int(args.get("limit", 50)), 100)

            if action == "search_knowledge":
                return srv.knowledge_search(args.get("query", ""), args.get("topic"))

            elif action == "search_decisions":
                return srv.decision_search(change_id or "GLOBAL", args.get("query", ""))

            elif action == "lookup_glossary":
                term = args.get("term", "")
                return {
                    "term": term,
                    "definition": srv.glossary_lookup(change_id or "GLOBAL", term)
                }

            elif action == "query_bridge":
                target = args.get("query") or args.get("target") or args.get("service", "")
                return srv.bridge_query_dependencies(target)

            elif action == "memory_digest":
                role_name = args.get("query") or args.get("topic") or "developer"
                return {"role": role_name, "digest": srv.memory_get_injected_digest(role_name, limit=min(limit, 10))}

            elif action == "memory_dream":
                return srv.memory_dream()

            elif action == "evolve_analyze":
                if not change_id:
                    raise ValueError("evolve_analyze requires 'change_id'.")
                return srv.evolve_analyze_traces(change_id, first_person_feedback=args.get("query"))

            elif action == "query_table":
                table = args.get("table", "").strip()
                allowed_tables = {
                    "change_state", "changes", "phase_handoff", "decision_ledger", "decision_log",
                    "decisions", "adrs", "architecture_adrs", "phase_progress", "progress_log",
                    "change_glossary", "project_glossary", "glossary", "cross_spec_bridge",
                    "bridge_contracts", "bridge", "project_knowledge", "knowledge",
                    "spec_requirements", "requirements", "spec_edge_cases", "edge_cases",
                    "spec_clarifications", "spec_stride_threats", "spec_threats", "threats",
                    "design_schemas", "schemas",
                    "design_endpoints", "endpoints", "design_components", "components",
                    "task_graph", "tasks", "dev_deviations", "qa_test_scenarios", "test_scenarios",
                    "scenarios", "qa_bugs", "bugs", "qa_verifications", "verifications",
                    "qa_hollow_tests", "gate_history", "gates", "blockers", "role_memory",
                    "release_plans", "state_audit_log", "audit_log", "intake_packages", "intake_ui_screens",
                    "test_execution_proofs", "proofs", "sprint_contracts", "rule_admission_ledger",
                    "admission_ledger", "memory_wiki_topics", "memory_wiki", "harness_incidents", "incidents"
                }
                if table not in allowed_tables:
                    raise ValueError(f"Table '{table}' not allowed. Allowed: {sorted(allowed_tables)}")

                filters = dict(args.get("filters") or {})
                if change_id and "change_id" not in filters and table not in ("project_knowledge", "knowledge", "rule_admission_ledger", "admission_ledger", "memory_wiki_topics", "memory_wiki"):
                    filters["change_id"] = change_id
                where_clauses = []
                params = []
                for k, v in sorted(filters.items()):
                    if not k.replace("_", "").isalnum():
                        continue
                    where_clauses.append(f"{k} = ?")
                    params.append(v)

                where_sql = f" WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
                sql = f"SELECT * FROM {table}{where_sql} LIMIT {limit};"
                cursor = conn.cursor()
                cursor.execute(sql, params)
                return [dict(r) for r in cursor.fetchall()]

            elif action == "safe_sql":
                sql = args.get("query", "").strip()
                sql_upper = sql.upper()
                is_read_only_pragma = bool(re.match(r"^PRAGMA\s+(TABLE_INFO|INDEX_LIST|FOREIGN_KEY_LIST|DATABASE_LIST)\b", sql_upper))
                if not (sql_upper.startswith("SELECT") or sql_upper.startswith("WITH") or is_read_only_pragma):
                    raise ValueError("safe_sql only allows read-only SELECT, WITH, or inspection PRAGMA statements.")

                denied = ["INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "ATTACH", "DETACH", "REPLACE"]
                for d in denied:
                    if re.search(r"\b" + d + r"\b", sql_upper):
                        raise ValueError(f"safe_sql contains forbidden keyword: {d}")

                cursor = conn.cursor()
                cursor.execute(sql)
                rows = cursor.fetchmany(limit)
                return [dict(r) for r in rows]

            raise ValueError(f"Unknown inspect action: {action}")

        raise ValueError(f"Unknown tool name: {name}")

    finally:
        conn.close()


def _compact_value(val: Any, max_str: int = 240, max_list: int = 12, preserve_top_keys: bool = False) -> Any:
    """Recursively compact verbose payloads for response_format='concise' (~50-65% token savings)."""
    if isinstance(val, str):
        return val if len(val) <= max_str else val[:max_str] + "… [truncated; pass response_format='detailed']"
    if isinstance(val, list):
        trimmed = [_compact_value(x, max_str=max_str, max_list=max_list) for x in val[:max_list]]
        if len(val) > max_list:
            trimmed.append(f"… (+{len(val) - max_list} more; pass response_format='detailed')")
        return trimmed
    if isinstance(val, dict):
        if preserve_top_keys:
            return {
                k: _compact_value(v, max_str=max_str, max_list=max_list)
                for k, v in val.items()
            }
        return {
            k: _compact_value(v, max_str=max_str, max_list=max_list)
            for k, v in val.items()
            if v not in (None, "", [], {})
        }
    return val


_CONCISE_DEFAULT_TOOLS = frozenset({"sdlc_get_work_context", "sdlc_inspect_query"})


def _resolve_response_format(tool_name: str, args: Dict[str, Any]) -> str:
    default_fmt = "concise" if tool_name in _CONCISE_DEFAULT_TOOLS else "detailed"
    return str((args or {}).get("response_format", default_fmt)).lower()


def _format_actionable_error(tool_name: str, args: Dict[str, Any], exc: Exception) -> str:
    """Attach an actionable next-step hint to MCP errors per ACI best practices."""
    msg = str(exc)
    low = msg.lower()
    if "exit_code" in low or "manual" in low or "proof" in low:
        hint = "Run tests via `bin/sdlc-test-run --change <id> --task <T> -- <cmd>` and pass the emitted `proof_id` and `exit_code=0`."
    elif "table" in low and "not allowed" in low:
        hint = "Call `sdlc_inspect_query` with one of the listed allowed tables or use `action='safe_sql'` with a read-only SELECT."
    elif "not found" in low or "does not exist" in low:
        hint = "Call `sdlc_manage_lifecycle(action='list')` or `action='status'` to verify the active `change_id`."
    elif "gate" in low or "unclear" in low or "orphan" in low:
        hint = "Call `sdlc_manage_lifecycle(action='gate_inspect', change_id=..., gate_name=...)` to inspect exact blockers."
    else:
        hint = f"Verify required arguments for `{tool_name}` (action='{args.get('action', '')}') and retry."
    return f"ERROR: {msg}\nNext step: {hint}"


def dispatch_tool(name: str, args: Dict[str, Any]) -> Any:
    """Execute MCP tool and automatically record an OTel GenAI raw execution trace span."""
    t0 = time.perf_counter()
    cid = args.get("change_id")
    actor = args.get("actor_role") or args.get("approver") or os.environ.get("SDLC_ACTIVE_ROLE", "agent")
    action = args.get("action", "call")
    try:
        res = _dispatch_tool_inner(name, args)
        if _resolve_response_format(name, args) == "concise":
            res = _compact_value(res, preserve_top_keys=(name == "sdlc_get_work_context"))
        dur = (time.perf_counter() - t0) * 1000.0
        status = "OK"
        err_type = None
        if isinstance(res, dict) and res.get("can_pass") is False:
            status = "ERROR"
            err_type = f"GATE_BLOCKED:{args.get('gate_name', 'UNKNOWN')}"
        emit_otel_span(
            span_kind="execute_tool",
            name=name,
            actor_role=actor,
            change_id=cid or (res.get("change_id") if isinstance(res, dict) else None),
            attrs={"mcp.tool.name": name, "tool.action": action},
            status=status,
            error_type=err_type,
            duration_ms=dur,
        )
        return res
    except Exception as exc:
        dur = (time.perf_counter() - t0) * 1000.0
        hint = emit_otel_span(
            span_kind="execute_tool",
            name=name,
            actor_role=actor,
            change_id=cid,
            attrs={"mcp.tool.name": name, "tool.action": action, "error.msg": str(exc)[:240]},
            status="ERROR",
            error_type=type(exc).__name__,
            duration_ms=dur,
        )
        if hint:
            raise type(exc)(f"{str(exc)} | {hint}") from exc
        raise


# =============================================================================
# JSON-RPC 2.0 PROTOCOL ENGINE OVER STDIO
# =============================================================================
def send_rpc_response(msg: Dict[str, Any]):
    """Write strict JSON-RPC message directly to raw stdout with newline delimiter."""
    payload = json.dumps(msg)
    RAW_STDOUT.write(f"{payload}\n")
    RAW_STDOUT.flush()


def handle_request(req: Dict[str, Any]):
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params", {})

    # Protocol initialization
    if method == "initialize":
        send_rpc_response({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {
                    "tools": {"listChanged": False}
                },
                "serverInfo": {
                    "name": "sdlc-context-engine",
                    "version": KIT_VERSION
                }
            }
        })
        return

    # Client notification after init
    if method == "notifications/initialized":
        return

    # Tools catalog
    if method == "tools/list":
        send_rpc_response({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": TOOLS}
        })
        return

    # Tool invocation
    if method == "tools/call":
        tool_name = params.get("name")
        tool_args = params.get("arguments", {})
        try:
            res_data = dispatch_tool(tool_name, tool_args)
            is_concise = _resolve_response_format(tool_name or "", tool_args or {}) == "concise"
            text_out = (
                json.dumps(res_data, separators=(",", ":"), sort_keys=True, ensure_ascii=False, default=str)
                if is_concise
                else json.dumps(res_data, indent=2, sort_keys=True, ensure_ascii=False, default=str)
            )
            send_rpc_response({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": text_out
                        }
                    ],
                    "isError": False
                }
            })
        except Exception as e:
            send_rpc_response({
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": _format_actionable_error(tool_name or "unknown", tool_args or {}, e)
                        }
                    ],
                    "isError": True
                }
            })
        return

    # Ping / keep-alive
    if method == "ping":
        send_rpc_response({"jsonrpc": "2.0", "id": req_id, "result": {}})
        return

    # Unknown method
    if req_id is not None:
        send_rpc_response({
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"}
        })


def main():
    def shutdown(signum=None, frame=None):
        log_debug("MCP Server shutting down cleanly.")
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    log_debug("SDLC Context Engine MCP Server started (listening on stdin).")

    try:
        while True:
            line = sys.stdin.readline()
            if not line:
                # EOF: Client (Cursor/Claude) disconnected or closed stdin
                break
            line_str = line.strip()
            if not line_str:
                continue

            try:
                req = json.loads(line_str)
                handle_request(req)
            except json.JSONDecodeError as e:
                log_debug(f"JSON decode error: {e}")
                send_rpc_response({
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error: Invalid JSON"}
                })
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        shutdown()


if __name__ == "__main__":
    main()
