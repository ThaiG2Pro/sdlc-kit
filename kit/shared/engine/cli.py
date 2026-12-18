#!/usr/bin/env python3
"""
Ultra-Fast CLI Entry Point for SDLC Context Engine: `sdlc-ctx`.
Zero external dependencies (uses standard library only).

Optimized for sub-millisecond execution:
1. Fast-path argument parsing (0.01ms vs 40ms argparse overhead).
2. Lazy module loading (only imports the specific domain service required).
3. Zero-query schema check (verifies file on disk, avoiding sqlite_master queries).
"""

import os
import sys
import json
from typing import Any, Tuple, Optional, Dict

ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)


def load_json_input(flags: Dict[str, Any]) -> Any:
    file_path = flags.get("file") or flags.get("input_file")
    if file_path:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    raw_json = flags.get("json") or flags.get("data")
    if raw_json:
        return json.loads(raw_json)
    if not sys.stdin.isatty():
        try:
            return json.load(sys.stdin)
        except Exception:
            return None
    return None


def output(data: Any, as_json: bool = True):
    if as_json:
        print(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False, default=str))
    else:
        print(data)


def get_db(db_path: Optional[str] = None):
    """Get active connection, initializing schema only if DB file is absent or empty."""
    from db import get_connection, DEFAULT_DB_PATH
    target = db_path or DEFAULT_DB_PATH
    if not (os.path.exists(target) and os.path.getsize(target) > 0):
        from db import init_db
        return init_db(target)
    return get_connection(target)


_BOOL_FLAGS = frozenset({
    "help", "checkpoint", "no_write", "strict_ledger",
    "quiet", "verbose", "dry_run", "quick", "force", "failfast", "all",
})


def parse_args(argv: list) -> Tuple[Optional[str], Optional[str], Dict[str, Any]]:
    """
    Sub-millisecond argument parser.
    Supports --flag, --key value, --key=value, and values that begin with '-' or '--'
    (e.g. --reason "--session-id errors..." or --description "- Bullet 1").
    """
    if len(argv) < 2 or (len(argv) == 2 and argv[1] in ("-h", "--help", "help")):
        return None, None, {}

    domain = None
    action = None
    flags: Dict[str, Any] = {}
    i = 1

    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            flags["help"] = True
            i += 1
        elif arg.startswith("--"):
            body = arg[2:]
            if "=" in body:
                raw_k, val = body.split("=", 1)
                flags[raw_k.replace("-", "_")] = val
                i += 1
                continue
            key = body.replace("-", "_")
            if key in _BOOL_FLAGS:
                flags[key] = True
                i += 1
            elif key == "json":
                if i + 1 < len(argv) and argv[i + 1].lstrip().startswith(("{", "[")):
                    flags["json"] = argv[i + 1]
                    i += 2
                else:
                    flags["json"] = True
                    i += 1
            else:
                if i + 1 < len(argv) and argv[i + 1] not in ("-h", "--help"):
                    flags[key] = argv[i + 1]
                    i += 2
                else:
                    flags[key] = ""
                    i += 1
        elif arg.startswith("-") and len(arg) > 1:
            body = arg[1:]
            if "=" in body:
                raw_k, val = body.split("=", 1)
                flags[raw_k.replace("-", "_")] = val
                i += 1
                continue
            key = body.replace("-", "_")
            if key in _BOOL_FLAGS:
                flags[key] = True
                i += 1
            else:
                if i + 1 < len(argv) and argv[i + 1] not in ("-h", "--help"):
                    flags[key] = argv[i + 1]
                    i += 2
                else:
                    flags[key] = ""
                    i += 1
        else:
            if domain is None:
                domain = arg
            elif action is None:
                action = arg
            i += 1

    if flags.get("help") and not domain:
        return None, None, {}

    return domain, action, flags


DOMAIN_HELP: Dict[str, str] = {
    "admission": """Usage: bin/sdlc-ctx admission <record|list> [options]

Actions:
  record  Record a SkillAlchemy 3-Bucket Admission Gate decision
    Required:
      --rule-id <id>          Unique rule ID (alias: --rule, --id)
      --provenance-ref <ref>  Evidence reference, e.g. 'live_probe:exit_0' or 'git:a1b2c3' (alias: --provenance)
      --reason <text>         Why the model cannot infer this rule from live code (alias: --why)
    Optional:
      --target <artifact>     Target file (default: AGENTS.md, e.g. context/stack.md)
      --bucket <enum>         GENERAL_RULE | SCOPED_REFERENCE | EXCLUDED (default: GENERAL_RULE)
      --provenance-type <e>   LIVE_CMD_PROBE | GIT_HOTSPOT | TRANSCRIPT_2X | VERSION_DOC | OWNER_CONFIRMED (default: LIVE_CMD_PROBE)
      --summary <text>        Short rule summary

  list    List recorded admission rules
    Optional:
      --bucket <enum>         Filter by GENERAL_RULE | SCOPED_REFERENCE | EXCLUDED

Example:
  bin/sdlc-ctx admission record --rule-id R-CMD-001 --target context/stack.md --bucket SCOPED_REFERENCE --provenance-type LIVE_CMD_PROBE --provenance-ref "live_probe:exit_0" --reason "Custom test wrapper flags cannot be inferred from package.json" --summary "Use npm test"
""",
    "intake": """Usage: bin/sdlc-ctx intake <save-ticket|save-ui-screen|get-summary> [options]

Actions:
  save-ticket     Persist normalized external ticket metadata
    Required:
      --ticket-id <id>        External ticket ID (alias: --ticket)
      --slug <slug>           Change slug (or pass existing --change <id>)
    Optional:
      --subject <text>        Ticket title (alias: --title, --summary)
      --description <text>    Sanitized description (alias: --payload)
      --status <status>       Raw ticket status
      --assignee <name>       Ticket assignee
      --figma-url <url>       Figma link (alias: --figma)

  save-ui-screen  Persist Figma/UI screen specification
    Required:
      --change <id>           Target Change ID (or existing --ticket-id <id>)
    Optional:
      --screen-name <name>    Screen name (alias: --screen)
      --screen-id <id>        Screen ID (default: SCR-<SCREEN-NAME>)
      --purpose <text>        Screen purpose
      --route <path>          App route / URL
      --layout <text>         Layout description (alias: --layout-spec)
      --components <json>     JSON array of UI components
      --fields <json>         JSON array of data fields
      --figma-url <url>       Figma URL (alias: --figma)
      --image-path <path>     Local screenshot path (alias: --figma-image-path)

  get-summary     Fetch intake package + UI screens
    --change <id> | --ticket-id <id>
""",
    "knowledge": """Usage: bin/sdlc-ctx knowledge <index-file|index-batch|search> [options]

Actions:
  index-file   Index a single markdown file (--file <path> [--doc-type context])
  index-batch  Index all markdown files in a directory (--dir <dir> [--doc-type context])
  search       Full-text search indexed knowledge (--query <text> [--topic <topic>])
""",
    "change": """Usage: bin/sdlc-ctx change <init|get|list|status|transition|scope|model-tier> [options]
  init:       --slug <slug> [--type feature|cr|bugfix|hotfix|rebuild|spike|tech-debt] [--rigor lite|standard|full] [--ticket-id <id>] [--model-tier frontier-lean|balanced|max-quality]
  get|status: --change <id>
  transition: --change <id> --phase <phase>
  scope:      --change <id> --scope <lite|standard|full>
  model-tier: --change <id> --model-tier <frontier-lean|balanced|max-quality>
""",
    "retro": """Usage: bin/sdlc-ctx retro <status> [--repo <dir>] [--json]
""",
}


def show_domain_help(domain: str, action: Optional[str] = None):
    if domain in DOMAIN_HELP:
        print(DOMAIN_HELP[domain].rstrip())
    else:
        print(f"No dedicated help for domain '{domain}'. Showing global CLI reference:\n")
        show_help()


def show_help():
    print("""SDLC Context Engine CLI (sdlc-ctx) - Ultra-Fast SQLite Context Protocol

Usage:
  bin/sdlc-ctx <domain> <action> [options]

Domains:
  change     Lifecycle commands (init, get, list, status, transition, scope)
  gate       Quality gate audits (inspect, pass, block, history)
  task       Implementation tasks (create, next, start, complete, list, get, inspect-work-context)
  spec       Requirements & Specs (add-req, add-req-batch, list-req, commit-spec-lock, add-edge, list-edge, record-clarification, add-threat)
  arch       Architecture & Design (record-adr, list-adrs, record-endpoint, list-endpoints, record-schema, list-schemas, list-components, commit-review)
  flex       Surgical hot-patching (patch-req, deprecate-req, supersede-adr, split-task, preview-impact, override, qa-mark-known-issue)
  qa         Verification & Testing (verification-matrix, list-scenarios, create-scenario, create-scenarios-batch, record-tests-batch, report-bug, record-verification)
  bug        Defect management (list, get, report, fix, retest)
  handoff    Inter-phase baton (create, get-latest, get-reading-order, get-risky-areas)
  intake     Intake tickets & UI (save-ticket, save-ui-screen, get-summary)
  knowledge  Context indexing & FTS (index-file, index-batch, search)
  role       4-Layer role memory (remember, recall, digest, dream)
  memory     Alias for 4-Layer memory (dream, digest, remember, recall)
  proof      Deterministic test execution proofs (record, verify)
  incident   Harness Problem Report Tool (report, list)
  admission  SkillAlchemy 3-Bucket Evidence Gate (record, list)
  evolve     Phase 6 Raw-Trace Evolution (analyze)
  bridge     Cross-spec contracts (export-service, query)
  sync       Git markdown export/import (export, import)

Options:
  --change <id>       Target Change ID
  --gate <name>       Gate Name (S1, S2, S3, S4, S5, S6)
  --task <id>         Task ID
  --req <id>          Requirement ID
  --dir <path>        Output/Input directory
  -h, --help          Show this reference guide
""")


def main():
    domain, action, flags = parse_args(sys.argv)

    if flags.get("help"):
        if domain:
            show_domain_help(domain, action)
        else:
            show_help()
        sys.exit(0)

    if not domain or not action:
        if domain:
            show_domain_help(domain, None)
        else:
            show_help()
        sys.exit(0 if (len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help", "help")) else 1)

    change_id = flags.get("change") or flags.get("change_id")

    try:
        conn = get_db(flags.get("db"))

        # =====================================================================
        # DOMAIN 1: CHANGE & GATE (State Machine)
        # =====================================================================
        if domain == "change":
            from state_machine import SDLCStateMachine, StateMachineException
            sm = SDLCStateMachine(conn)
            if action == "init":
                res = sm.change_init(
                    slug=flags.get("slug", "feature"),
                    work_type=flags.get("type") or flags.get("work_type", "feature"),
                    ticket_id=flags.get("ticket_id") or flags.get("ticket"),
                    rigor=flags.get("rigor", "lite"),
                    change_id=change_id,
                    model_tier=flags.get("model_tier", "frontier-lean"),
                )
                output(res)
            elif action == "model-tier":
                output(sm.change_set_model_tier(change_id, flags.get("model_tier") or flags.get("tier", "frontier-lean")))
            elif action == "get":
                output(sm.change_get_state(change_id))
            elif action == "list":
                output(sm.change_list(limit=int(flags.get("limit", 20))))
            elif action == "status":
                output(sm.change_status_report(change_id))
            elif action == "transition":
                output(sm.change_transition_phase(change_id, flags.get("phase")))
            elif action == "scope":
                output(sm.change_escalate_scope(change_id, flags.get("scope"), flags.get("reason", "")))
            else:
                sys.stderr.write(f"Unknown change action: {action}\n")
                sys.exit(1)

        elif domain == "gate":
            from state_machine import SDLCStateMachine, StateMachineException
            sm = SDLCStateMachine(conn)
            gate_name = flags.get("gate") or flags.get("gate_name")
            if action == "inspect":
                output(sm.gate_inspect(change_id, gate_name))
            elif action == "pass":
                output(sm.gate_attempt_pass(
                    change_id,
                    gate_name,
                    flags.get("approver", "orchestrator"),
                    flags.get("force_reason")
                ))
            elif action == "block":
                output(sm.gate_record_blocker(
                    change_id,
                    gate_name,
                    flags.get("blocker_type", "AUDIT_FAIL"),
                    flags.get("details", "")
                ))
            elif action in ("history", "list"):
                output(sm.gate_list_history(change_id))
            else:
                sys.stderr.write(f"Unknown gate action: {action}\n")
                sys.exit(1)

        # =====================================================================
        # DOMAIN 2: TASK
        # =====================================================================
        elif domain == "task":
            if action in ("start", "complete"):
                from state_machine import SDLCStateMachine, StateMachineException
                sm = SDLCStateMachine(conn)
                task_id = flags.get("task") or flags.get("task_id")
                if action == "start":
                    output(sm.task_start(change_id, task_id))
                elif action == "complete":
                    exit_code = int(flags.get("exit", flags.get("exit_code", 0)))
                    output(sm.task_complete(
                        change_id,
                        task_id,
                        flags.get("cmd", flags.get("test_cmd", "")),
                        flags.get("out", flags.get("test_output", "")),
                        exit_code,
                        proof_id=flags.get("proof_id") or flags.get("proof"),
                    ))
            else:
                from services import SDLCServices, SDLCServiceException
                srv = SDLCServices(conn)
                if action == "next":
                    res = srv.task_get_next_active(change_id)
                    output(res or {"status": "NO_ACTIVE_TASKS"})
                elif action in ("inspect-work-context", "inspect-context", "work-context", "context", "get-work-context"):
                    output(srv.task_inspect_work_context(change_id, flags.get("task") or flags.get("task_id")))
                elif action == "list":
                    output(srv.task_list_all(change_id, status=flags.get("status")))
                elif action in ("get", "details"):
                    output(srv.task_get_details(change_id, flags.get("task") or flags.get("task_id")))
                elif action in ("create", "add"):
                    mapped_acs = flags.get("acs", "[]")
                    if isinstance(mapped_acs, str):
                        try:
                            mapped_acs = json.loads(mapped_acs)
                        except Exception:
                            mapped_acs = [mapped_acs]
                    depends_on = flags.get("depends", "[]")
                    if isinstance(depends_on, str):
                        try:
                            depends_on = json.loads(depends_on)
                        except Exception:
                            depends_on = [depends_on]
                    output(srv.task_create(
                        change_id=change_id,
                        task_id=flags.get("task") or flags.get("task_id", "T1"),
                        order=int(flags.get("order", flags.get("order_index", 1))),
                        title=flags.get("title", ""),
                        file=flags.get("file", flags.get("target_file", "")),
                        mapped_acs=mapped_acs,
                        depends_on=depends_on,
                        is_checkpoint=bool(flags.get("checkpoint", False))
                    ))
                else:
                    sys.stderr.write(f"Unknown task action: {action}\n")
                    sys.exit(1)

        # =====================================================================
        # DOMAIN 3: FLEXIBLE SURGICAL PATCHING
        # =====================================================================
        elif domain == "flex":
            from flexible import SDLCFlexibleEngine, FlexibleEngineException
            flex = SDLCFlexibleEngine(conn)
            item_id = flags.get("item_id") or flags.get("req") or flags.get("task") or flags.get("adr")

            if action == "patch-req":
                output(flex.flex_patch_requirement(
                    change_id, item_id, {"title": flags.get("title")}, flags.get("reason", "Manual patch")
                ))
            elif action == "deprecate-req":
                output(flex.flex_deprecate_requirement(change_id, item_id, flags.get("reason", "Deprecated")))
            elif action == "supersede-adr":
                output(flex.flex_supersede_decision(
                    change_id, item_id, flags.get("title", "Superseded"), flags.get("reason", "Superseded")
                ))
            elif action == "split-task":
                subtasks = json.loads(flags.get("subtasks", "[]")) if isinstance(flags.get("subtasks"), str) else []
                output(flex.flex_split_task(change_id, item_id, subtasks, flags.get("reason", "Task split")))
            elif action == "preview-impact":
                output(flex.flex_amendment_preview_impact(change_id, flags.get("item_type", "requirement"), item_id))
            elif action == "override":
                output(flex.flex_break_glass_override(
                    change_id, item_id, flags.get("rule", "OVERRIDE_RULE"),
                    flags.get("reason", "Emergency override"), flags.get("approver", "tech-lead")
                ))
            elif action == "qa-mark-known-issue":
                output(flex.flex_qa_mark_known_issue(
                    change_id, flags.get("bug_id") or item_id,
                    flags.get("reason", "Approved known issue"), flags.get("approved_by", "tech-lead")
                ))
            else:
                sys.stderr.write(f"Unknown flex action: {action}\n")
                sys.exit(1)

        # =====================================================================
        # DOMAIN 4: SPEC, ARCH, QA, KNOWLEDGE, INTAKE, HANDOFF, ROLE, BRIDGE, SYNC
        # =====================================================================
        else:
            from services import SDLCServices, SDLCServiceException
            srv = SDLCServices(conn)

            if domain == "spec":
                if action == "add-req":
                    output(srv.spec_add_requirement(
                        change_id=change_id,
                        req_id=flags.get("req") or flags.get("req_id"),
                        type=flags.get("type", "AC"),
                        tag=flags.get("tag", "CONFIRMED"),
                        title=flags.get("title", ""),
                        gwt=flags.get("gwt")
                    ))
                elif action == "add-req-batch":
                    batch_data = load_json_input(flags)
                    if not batch_data or not isinstance(batch_data, list):
                        sys.stderr.write("ERROR: Batch data must be a JSON array of requirement objects\n")
                        sys.exit(1)
                    output(srv.spec_add_requirements_batch(change_id, batch_data))
                elif action == "add-edge-batch":
                    batch_data = load_json_input(flags)
                    if not batch_data or not isinstance(batch_data, list):
                        sys.stderr.write("ERROR: Batch data must be a JSON array of edge case objects\n")
                        sys.exit(1)
                    output(srv.spec_add_edge_cases_batch(change_id, batch_data))
                elif action == "list-req":
                    output(srv.spec_list_requirements(change_id, type=flags.get("type"), tag=flags.get("tag")))
                elif action == "commit-spec-lock":
                    output(srv.spec_commit_spec_lock(change_id, flags.get("scope", "standard")))
                elif action == "add-edge":
                    output(srv.spec_add_edge_case(
                        change_id=change_id,
                        category=flags.get("category", "BOUNDARY"),
                        scenario=flags.get("scenario", flags.get("description", "")),
                        expected_behavior=flags.get("expected", "Error or fallback"),
                        mapped_ac_id=flags.get("mapped_ac")
                    ))
                elif action == "list-edge":
                    output(srv.spec_list_edge_cases(change_id))
                elif action == "record-clarification":
                    output(srv.spec_record_clarification(
                        change_id=change_id,
                        question=flags.get("question", ""),
                        impact=flags.get("impact", "Architecture"),
                        proposed_guess=flags.get("guess", flags.get("answer", ""))
                    ))
                elif action == "add-threat":
                    output(srv.spec_add_stride_threat(
                        threat_id=flags.get("threat_id"),
                        change_id=change_id,
                        category=flags.get("category", "S"),
                        description=flags.get("desc", flags.get("description", "")),
                        mitigation_strategy=flags.get("mitigation", ""),
                        mapped_ac_id=flags.get("mapped_ac")
                    ))
                else:
                    sys.stderr.write(f"Unknown spec action: {action}\n")
                    sys.exit(1)

            elif domain == "arch":
                if action == "record-adr":
                    options = flags.get("options")
                    if isinstance(options, str):
                        try:
                            options = json.loads(options)
                        except Exception:
                            options = [options]
                    else:
                        options = options or ["Option A", "Option B"]
                    output(srv.design_add_adr(
                        change_id=change_id,
                        adr_id=flags.get("adr_id"),
                        title=flags.get("title", ""),
                        context=flags.get("context", ""),
                        options=options,
                        chosen=flags.get("chosen", flags.get("decision", "")),
                        rationale=flags.get("rationale", "")
                    ))
                elif action in ("list-adrs", "adrs"):
                    output(srv.design_list_adrs(change_id, status=flags.get("status")))
                elif action == "record-endpoint":
                    def _parse_opt_json(val, fallback):
                        if val is None:
                            return fallback
                        if isinstance(val, (dict, list)):
                            return val
                        try:
                            return json.loads(val)
                        except Exception:
                            return fallback
                    req_s = _parse_opt_json(flags.get("request_schema") or flags.get("req_schema"), {})
                    res_s = _parse_opt_json(flags.get("response_schema") or flags.get("res_schema"), {})
                    if flags.get("summary") and isinstance(res_s, dict) and "summary" not in res_s:
                        res_s = dict(res_s, summary=flags.get("summary"))
                    errs = _parse_opt_json(flags.get("error_codes") or flags.get("errors"), [])
                    output(srv.design_set_endpoint(
                        change_id=change_id,
                        method=flags.get("method", "GET"),
                        path=flags.get("path", "/"),
                        req_schema=req_s,
                        res_schema=res_s,
                        errors=errs,
                    ))
                elif action in ("list-endpoints", "endpoints"):
                    output(srv.design_list_endpoints(change_id))
                elif action == "record-schema":
                    tname = flags.get("table") or flags.get("table_name") or flags.get("entity") or flags.get("model_name")
                    if not tname:
                        sys.stderr.write("ERROR: arch record-schema requires --table <name> (or --entity <name>).\n")
                        sys.exit(1)
                    raw_cols = flags.get("columns") if flags.get("columns") is not None else flags.get("schema", "[]")
                    parsed_cols = json.loads(raw_cols) if isinstance(raw_cols, str) else raw_cols
                    if isinstance(parsed_cols, dict):
                        parsed_cols = [{"name": k, "type": str(v)} for k, v in parsed_cols.items()]
                    raw_idx = flags.get("indexes", "[]")
                    parsed_idx = json.loads(raw_idx) if isinstance(raw_idx, str) else raw_idx
                    output(srv.design_set_schema(
                        change_id=change_id,
                        table_name=tname,
                        columns=parsed_cols if isinstance(parsed_cols, list) else [],
                        indexes=parsed_idx if isinstance(parsed_idx, list) else [],
                        notes=flags.get("notes") or flags.get("migration_notes"),
                    ))
                elif action == "record-bundle":
                    bundle = load_json_input(flags) or {}
                    output(srv.design_record_bundle(
                        change_id=change_id or bundle.get("change_id"),
                        adrs=bundle.get("adrs"),
                        schemas=bundle.get("schemas"),
                        endpoints=bundle.get("endpoints"),
                        components=bundle.get("components"),
                        tasks=bundle.get("tasks"),
                        lock_sprint_contract=bundle.get("lock_sprint_contract", True),
                        verification_commands=bundle.get("verification_commands"),
                    ))
                elif action in ("list-schemas", "schemas"):
                    output(srv.design_list_schemas(change_id))
                elif action in ("list-components", "components"):
                    output(srv.design_list_components(change_id))
                elif action in ("commit-review", "review"):
                    output(srv.design_commit_review(change_id))
                else:
                    sys.stderr.write(f"Unknown arch action: {action}\n")
                    sys.exit(1)

            elif domain == "qa":
                if action == "verification-matrix":
                    output(srv.qa_get_verification_matrix(change_id))
                elif action in ("inspect-context", "audit-context"):
                    output(srv.qa_inspect_audit_context(change_id))
                elif action in ("list-scenarios", "list-tests", "scenarios"):
                    output(srv.qa_list_test_scenarios(change_id, ac_id=flags.get("ac") or flags.get("req")))
                elif action in ("create-scenario", "add-scenario"):
                    output(srv.qa_create_test_scenario(
                        change_id=change_id,
                        scenario_id=flags.get("scenario") or flags.get("scenario_id", "TC-01"),
                        mapped_ac=flags.get("ac") or flags.get("mapped_ac", "AC-01"),
                        title=flags.get("title", ""),
                        steps=flags.get("steps", ""),
                        expected=flags.get("expected", ""),
                        priority=flags.get("priority", "P1")
                    ))
                elif action == "create-scenarios-batch":
                    batch_data = load_json_input(flags)
                    if not batch_data or not isinstance(batch_data, list):
                        sys.stderr.write("ERROR: Batch data must be a JSON array of scenario objects\n")
                        sys.exit(1)
                    output(srv.qa_create_scenarios_batch(change_id, batch_data))
                elif action == "record-tests-batch":
                    batch_data = load_json_input(flags)
                    if not batch_data or not isinstance(batch_data, list):
                        sys.stderr.write("ERROR: Batch data must be a JSON array of test run objects\n")
                        sys.exit(1)
                    output(srv.qa_record_tests_batch(change_id, batch_data))
                elif action in ("report-bug", "report"):
                    raw_cls = str(flags.get("classification", "LOGIC-BUG")).upper().strip()
                    norm_cls = "LOGIC-BUG" if raw_cls == "LOGIC" else raw_cls
                    output(srv.qa_report_bug(
                        change_id=change_id,
                        bug_id=flags.get("bug_id") or flags.get("bug"),
                        severity=flags.get("severity", "MEDIUM"),
                        classification=norm_cls,
                        rca_phase=flags.get("rca_phase", "S4"),
                        title=flags.get("title", ""),
                        repro=flags.get("repro", flags.get("steps", ""))
                    ))
                elif action == "record-verification":
                    output(srv.qa_record_verification(
                        change_id=change_id,
                        scope=flags.get("scope", "module"),
                        total=int(flags.get("total", 0)),
                        passed=int(flags.get("passed", 0)),
                        failed=int(flags.get("failed", 0)),
                        coverage=float(flags.get("coverage", 0.0)),
                        verdict=flags.get("verdict", "GO"),
                        notes=flags.get("notes", "")
                    ))
                else:
                    sys.stderr.write(f"Unknown qa action: {action}\n")
                    sys.exit(1)

            elif domain == "bug":
                if action == "list":
                    output(srv.qa_list_bugs(change_id, severity=flags.get("severity"), status=flags.get("status")))
                elif action == "retest":
                    from state_machine import SDLCStateMachine
                    sm = SDLCStateMachine(conn)
                    output(sm.bug_retest(
                        change_id=change_id,
                        bug_id=flags.get("bug") or flags.get("bug_id"),
                        verdict=flags.get("verdict", "PASS"),
                        qa_notes=flags.get("notes", flags.get("qa_notes", ""))
                    ))
                elif action in ("submit-fix", "fix"):
                    from state_machine import SDLCStateMachine
                    sm = SDLCStateMachine(conn)
                    output(sm.bug_submit_fix(
                        change_id=change_id,
                        bug_id=flags.get("bug") or flags.get("bug_id"),
                        fix_commit_or_diff=flags.get("diff", flags.get("commit", "manual fix")),
                        regression_test_name=flags.get("test", flags.get("regression_test", "test_regression")),
                        red_proof_id=flags.get("red_proof_id") or flags.get("red_proof"),
                        green_proof_id=flags.get("green_proof_id") or flags.get("green_proof"),
                    ))
                elif action in ("report", "add", "report-bug"):
                    raw_cls = str(flags.get("classification", "LOGIC-BUG")).upper().strip()
                    norm_cls = "LOGIC-BUG" if raw_cls == "LOGIC" else raw_cls
                    output(srv.qa_report_bug(
                        change_id=change_id,
                        bug_id=flags.get("bug_id") or flags.get("bug"),
                        severity=flags.get("severity", "MEDIUM"),
                        classification=norm_cls,
                        rca_phase=flags.get("rca_phase", "S4"),
                        title=flags.get("title", ""),
                        repro=flags.get("repro", flags.get("steps", ""))
                    ))
                elif action in ("get", "details"):
                    output(srv.qa_get_bug_details(flags.get("bug") or flags.get("bug_id")))
                else:
                    sys.stderr.write(f"Unknown bug action: {action}\n")
                    sys.exit(1)

            elif domain == "handoff":
                if action == "get-latest":
                    output(srv.handoff_get_latest(change_id))
                elif action == "get-reading-order":
                    output(srv.handoff_get_reading_order(change_id))
                elif action == "get-risky-areas":
                    output(srv.handoff_get_risky_areas(change_id))
                else:
                    sys.stderr.write(f"Unknown handoff action: {action}\n")
                    sys.exit(1)

            elif domain == "intake":
                if action == "save-ticket":
                    tid = flags.get("ticket_id") or flags.get("ticket")
                    cid = change_id
                    if not cid and flags.get("slug"):
                        from state_machine import SDLCStateMachine
                        sm = SDLCStateMachine(conn)
                        cand_id = f"chg-{tid}-{flags['slug']}" if tid else f"chg-{flags['slug']}"
                        try:
                            sm.change_get_state(cand_id)
                            cid = cand_id
                        except Exception:
                            cid = sm.change_init(slug=flags["slug"], ticket_id=tid, change_id=cand_id)["change_id"]
                    if not cid or not tid:
                        sys.stderr.write("ERROR: intake save-ticket requires --ticket-id <id> and --change <id> (or --slug <slug>).\n")
                        sys.exit(1)
                    output(srv.intake_save_raw_ticket(
                        change_id=cid,
                        ticket_id=tid,
                        title=flags.get("title") or flags.get("subject") or flags.get("summary", tid),
                        description=flags.get("description") or flags.get("payload", ""),
                        raw_status=flags.get("status"),
                        assignee=flags.get("assignee"),
                        figma_url=flags.get("figma_url") or flags.get("figma"),
                    ))
                elif action == "save-ui-screen":
                    cid = change_id
                    if not cid and flags.get("ticket_id"):
                        cur = conn.cursor()
                        cur.execute("SELECT change_id FROM intake_packages WHERE ticket_id = ? LIMIT 1;", (flags["ticket_id"],))
                        row = cur.fetchone()
                        if row:
                            cid = row["change_id"]
                    if not cid:
                        sys.stderr.write("ERROR: intake save-ui-screen requires --change <id> (or an existing --ticket-id).\n")
                        sys.exit(1)
                    sname = flags.get("screen_name") or flags.get("screen") or "Screen"
                    sid = flags.get("screen_id") or f"SCR-{sname.upper().replace(' ', '-')}"
                    output(srv.intake_save_ui_screen(
                        change_id=cid,
                        screen_id=sid,
                        screen_name=sname,
                        purpose=flags.get("purpose", "UI Screen"),
                        route=flags.get("route"),
                        figma_image_path=flags.get("image_path") or flags.get("figma_image_path"),
                        layout_spec=flags.get("layout_spec") or flags.get("layout", "Standard layout"),
                        components_json=flags.get("components", "[]"),
                        data_fields_json=flags.get("fields", "[]"),
                        figma_url=flags.get("figma_url") or flags.get("figma"),
                    ))
                elif action == "get-summary":
                    output(srv.intake_get_summary(change_id or flags.get("ticket_id")))
                else:
                    sys.stderr.write(f"Unknown intake action: {action}\n")
                    sys.exit(1)

            elif domain == "knowledge":
                if action == "index-file":
                    output(srv.knowledge_index_file(flags.get("file_path") or flags.get("file"), flags.get("doc_type", "context")))
                elif action == "index-batch":
                    target = flags.get("dir") or flags.get("files") or flags.get("file") or flags.get("path")
                    output(srv.knowledge_index_batch(target or "./context", flags.get("doc_type", "context")))
                elif action == "search":
                    output(srv.knowledge_search(flags.get("query", ""), topic=flags.get("topic")))
                else:
                    sys.stderr.write(f"Unknown knowledge action: {action}\n")
                    sys.exit(1)

            elif domain in ("role", "memory"):
                if action == "remember":
                    role_arg = flags.get("role")
                    if not role_arg:
                        sys.stderr.write(
                            "ERROR: role remember requires --role <analyst|architect|developer|qa|intake|onboarder> and --lesson \"...\".\n"
                        )
                        sys.exit(1)
                    output(srv.memory_writeback(
                        role=role_arg,
                        change_id=change_id or "GLOBAL",
                        domain_tag=flags.get("topic") or flags.get("domain_tag", "general"),
                        lesson=flags.get("lesson", flags.get("memory_val", "")),
                        pattern=flags.get("pattern"),
                        evidence_trace_id=flags.get("trace_id"),
                    ))
                elif action == "recall":
                    output(srv.memory_search(
                        role=flags.get("role", "developer"),
                        domain_tag=flags.get("topic"),
                        query=flags.get("query")
                    ))
                elif action == "digest":
                    output({"digest": srv.memory_get_injected_digest(flags.get("role", "developer"), limit=int(flags.get("limit", 5)))})
                elif action in ("dream-prep", "dream"):
                    output(srv.memory_dream_prepare(repo_root=flags.get("repo") or flags.get("dir")))
                elif action == "wiki-put":
                    md_text = flags.get("markdown") or ""
                    md_file = flags.get("markdown_file") or flags.get("file")
                    if md_file and os.path.isfile(md_file):
                        with open(md_file, "r", encoding="utf-8") as fh:
                            md_text = fh.read()
                    raw_ids = flags.get("note_ids") or flags.get("notes") or ""
                    note_ids = [int(x.strip()) for x in str(raw_ids).split(",") if x.strip().isdigit()]
                    output(srv.memory_wiki_put(
                        role=flags.get("role", ""),
                        domain_tag=flags.get("topic") or flags.get("domain_tag", "general"),
                        consolidated_markdown=md_text,
                        source_note_ids=note_ids,
                        title=flags.get("title"),
                        occurrence_count=int(flags["occurrence_count"]) if flags.get("occurrence_count") else None,
                    ))
                else:
                    sys.stderr.write(f"Unknown {domain} action: {action}\n")
                    sys.exit(1)

            elif domain == "proof":
                from state_machine import SDLCStateMachine
                sm = SDLCStateMachine(conn)
                if action == "record":
                    output(sm.record_test_proof(
                        change_id=change_id,
                        command=flags.get("cmd") or flags.get("command", ""),
                        exit_code=int(flags.get("exit", flags.get("exit_code", 0))),
                        tests_passed=int(flags.get("passed", 0)),
                        tests_failed=int(flags.get("failed", 0)),
                        duration_ms=int(flags.get("duration_ms", 0)),
                        log_path=flags.get("log_path"),
                        diff_hash=flags.get("diff_hash"),
                        proof_kind=flags.get("kind", "STANDARD"),
                        task_id=flags.get("task") or flags.get("task_id"),
                        bug_id=flags.get("bug") or flags.get("bug_id"),
                    ))
                elif action == "verify":
                    output(sm.verify_test_proof(
                        change_id=change_id,
                        proof_id=flags.get("proof_id") or flags.get("proof", ""),
                        expected_kind=flags.get("kind"),
                    ))
                else:
                    sys.stderr.write(f"Unknown proof action: {action}\n")
                    sys.exit(1)

            elif domain == "incident":
                from state_machine import SDLCStateMachine
                sm = SDLCStateMachine(conn)
                if action == "report":
                    output(sm.report_harness_problem(
                        actor_role=flags.get("role", "orchestrator"),
                        category=flags.get("category", "ENV_BROKEN"),
                        detail=flags.get("detail") or flags.get("reason", ""),
                        change_id=change_id,
                        phase=flags.get("phase"),
                    ))
                elif action == "list":
                    output(sm.list_harness_incidents(change_id=change_id, status=flags.get("status")))
                else:
                    sys.stderr.write(f"Unknown incident action: {action}\n")
                    sys.exit(1)

            elif domain == "admission":
                if action == "record":
                    output(srv.admission_record_rule(
                        rule_id=flags.get("rule_id") or flags.get("rule") or flags.get("id", ""),
                        target_artifact=flags.get("target", "AGENTS.md"),
                        admission_bucket=flags.get("bucket", "GENERAL_RULE"),
                        provenance_type=flags.get("provenance_type", "LIVE_CMD_PROBE"),
                        provenance_ref=flags.get("provenance_ref") or flags.get("provenance", ""),
                        non_inferable_reason=flags.get("reason") or flags.get("why") or flags.get("why_not_inferable", ""),
                        rule_summary=flags.get("summary", ""),
                    ))
                elif action == "list":
                    output(srv.admission_list_rules(bucket=flags.get("bucket")))
                else:
                    sys.stderr.write(f"Unknown admission action: {action}\n")
                    sys.exit(1)

            elif domain == "retro":
                if action == "status":
                    res = srv.retro_status(repo_root=flags.get("repo") or flags.get("dir"))
                    if flags.get("json"):
                        output(res)
                    else:
                        gs = res["global_summary"]
                        print("=== SDLC Loop-2 Retro Status (User Trigger Dashboard) ===")
                        print(
                            f"Traces: {gs['trace_files']} files ({gs['total_spans']} spans, "
                            f"{gs['total_error_spans']} errors, {gs['total_hook_denies']} hook denies) | "
                            f"Open Incidents: {gs['open_incidents']} | "
                            f"Active Notes: {gs['active_memory_notes']} | Wiki Topics: {gs['wiki_topics']}"
                        )
                        if res["changes"]:
                            print("\nPer-Change Friction:")
                            for c in res["changes"][:15]:
                                print(
                                    f"  - {c['change_id']} [{c['phase']}/{c['status']}]: "
                                    f"errors={c['error_spans']} denies={c['hook_denies']} "
                                    f"bugs={c['qa_bugs']} hollows={c['hollow_tests']} "
                                    f"inc={c['incidents']} notes={c['active_notes']} "
                                    f"-> {c['recommended_trigger']}"
                                )
                        else:
                            print("\nNo active changes or traces recorded yet.")
                        if res["next_commands"]:
                            print("\nSuggested Next Commands (User-Triggered):")
                            for cmd in res["next_commands"]:
                                print(f"  * {cmd}")
                else:
                    sys.stderr.write(f"Unknown retro action: {action}\n")
                    sys.exit(1)

            elif domain == "evolve":
                if action in ("prepare", "analyze"):
                    output(srv.evolve_prepare_evidence(
                        change_id=change_id,
                        first_person_feedback=flags.get("feedback"),
                        write_packet=not bool(flags.get("no_write", False)),
                    ))
                elif action == "validate":
                    prop_text = flags.get("text") or ""
                    prop_file = flags.get("file")
                    is_file = bool(prop_file and os.path.isfile(prop_file))
                    if is_file:
                        with open(prop_file, "r", encoding="utf-8") as fh:
                            prop_text = fh.read()
                    require_ledger = is_file or bool(flags.get("strict_ledger", False))
                    res = srv.evolve_validate_proposal(
                        prop_text,
                        change_id=change_id,
                        require_delta_ledger=require_ledger,
                    )
                    output(res)
                    if not res.get("passed", res["generalization_gate"]["passed"]):
                        sys.exit(1)
                else:
                    sys.stderr.write(f"Unknown evolve action: {action}\n")
                    sys.exit(1)

            elif domain == "bridge":
                if action == "export-service":
                    output(srv.bridge_export_service(
                        change_id=change_id,
                        service_name=flags.get("service"),
                        endpoint_or_symbol=flags.get("symbol", flags.get("endpoint", "")),
                        contract_summary=flags.get("summary", "")
                    ))
                elif action == "query":
                    output(srv.bridge_query_dependencies(flags.get("target") or flags.get("service")))
                else:
                    sys.stderr.write(f"Unknown bridge action: {action}\n")
                    sys.exit(1)

            elif domain == "sync":
                if action == "export":
                    output({"exported_files": srv.sync_export_all_markdown(change_id, flags.get("dir", "./openspec/changes"))})
                elif action == "import":
                    output(srv.sync_import_all_markdown(change_id, flags.get("dir", "./openspec/changes")))
                else:
                    sys.stderr.write(f"Unknown sync action: {action}\n")
                    sys.exit(1)
            else:
                sys.stderr.write(f"Unknown domain: {domain}\n")
                sys.exit(1)

        conn.close()

    except Exception as e:
        sys.stderr.write(f"ERROR: {str(e)}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
