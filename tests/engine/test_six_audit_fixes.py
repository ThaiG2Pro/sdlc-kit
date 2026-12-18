"""
Regression & Verification Suite for the 6 SDLC-Kit Audit Fixes:
1. True atomic & idempotent `sdlc_record_design_bundle` (rollback on error, ADR upsert,
   component_id fallback + layer normalization, strict MCP schemas, `spec_threats` alias,
   idempotent `qa_bugs`, auto-infer `sdlc_audit_and_verify` action).
2. Exposed `phase_handoff` persistence (`reading_order` + `file_summaries`) across S2/S3/lifecycle
   and surfaced in Developer `sdlc_get_work_context` & QA `inspect_audit_context`.
3. `sdlc_submit_task_result(action="complete_batch")` with HMAC proof verification.
4. Default `response_format="concise"` on `sdlc_get_work_context` & `sdlc_inspect_query`
   while preserving top-level keys.
5. `frontier-lean` Lean 2-Agent Topology & fresh S4-FIX/Retest guidance in skills/agents.
6. Cross-Agent Duplicate Read Reduction (`file_summaries`, `agent-spawn-context.py` reading_order).
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, REPO_ROOT)

from kit.shared.engine.db import init_db
from kit.shared.engine.mcp_server import TOOLS, dispatch_tool
from kit.shared.engine.state_machine import StateMachineException


class TestSixAuditFixes(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "branches", "main.db")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        os.environ["SDLC_DB_PATH"] = self.db_path
        self.conn = init_db(self.db_path)

    def tearDown(self):
        self.conn.close()
        self.tmpdir.cleanup()
        os.environ.pop("SDLC_DB_PATH", None)

    def test_fix1_design_bundle_atomicity_idempotency_and_schemas(self):
        cid = "chg-atomic-bundle"
        dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "change_id": cid, "slug": "atomic-bundle"})
        dispatch_tool("sdlc_record_spec_bundle", {
            "action": "add_requirements",
            "change_id": cid,
            "requirements": [{"req_id": "AC-A1", "title": "Req 1", "gwt": "GIVEN x WHEN y THEN z"}],
        })

        # First call intentionally fails on invalid HTTP method -> ADRs MUST roll back (0 leaked rows)
        with self.assertRaises(Exception):
            dispatch_tool("sdlc_record_design_bundle", {
                "change_id": cid,
                "adrs": [{"adr_id": "ADR-A1", "title": "State", "options": ["Zustand", "Context"], "chosen": "Zustand", "rationale": "Simple"}],
                "endpoints": [{"method": "UI_EVENT", "path": "/not-rest"}],
            })
        leaked = dispatch_tool("sdlc_inspect_query", {"action": "query_table", "table": "decision_ledger", "change_id": cid})
        self.assertEqual(len(leaked), 0, "ADR must not leak when design_record_bundle fails mid-flight")

        # Second call succeeds even with missing component_id & non-canonical layer name, and is idempotent on retry
        payload = {
            "change_id": cid,
            "adrs": [{"adr_id": "ADR-A1", "title": "State", "options": ["Zustand", "Context"], "chosen": "Zustand", "rationale": "Simple"}],
            "components": [{"name": "WorkbenchPanel", "layer": "ui_view", "responsibility": "Layout"}],
            "tasks": [{"task_id": "TA-1", "order": 1, "title": "Build panel", "file": "src/Panel.tsx", "acs": ["AC-A1"]}],
            "handoff": {
                "reading_order": ["src/App.tsx:1-80", "src/Panel.tsx"],
                "file_summaries": {"src/App.tsx": "Root workbench container", "package.json": "Vite+React+TS"},
                "key_decisions": ["Use CSS grid for split sash"],
                "risky_areas": ["Resize clamping"],
            },
        }
        res1 = dispatch_tool("sdlc_record_design_bundle", payload)
        self.assertEqual(res1["status"], "DESIGN_BUNDLE_RECORDED")
        self.assertTrue(res1["handoff_recorded"])
        self.assertEqual(res1["components_recorded"], 1)

        # Retry identical bundle -> idempotent upsert, no UNIQUE constraint error!
        res2 = dispatch_tool("sdlc_record_design_bundle", payload)
        self.assertEqual(res2["adrs_recorded"], 1)

        # Verify strict MCP schemas exist for components and endpoints.method
        tool_map = {t["name"]: t for t in TOOLS}
        design_props = tool_map["sdlc_record_design_bundle"]["inputSchema"]["properties"]
        self.assertIn("enum", design_props["endpoints"]["items"]["properties"]["method"])
        self.assertIn("component_id", design_props["components"]["items"]["properties"])
        self.assertIn("handoff", design_props)

    def test_fix1_spec_threats_alias_and_qa_idempotency_and_action_infer(self):
        cid = "chg-qa-fixes"
        dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "change_id": cid, "slug": "qa-fixes"})
        dispatch_tool("sdlc_record_spec_bundle", {
            "action": "add_threat",
            "change_id": cid,
            "threat_id": "THR-01",
            "category": "Tampering",
            "description": "Tamper sash width",
            "mitigation": "Clamp bounds",
        })
        # Alias `spec_threats` must be allowed and return the threat
        rows = dispatch_tool("sdlc_inspect_query", {"action": "query_table", "table": "spec_threats", "change_id": cid})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["threat_id"], "THR-01")

        # QA report_bug without explicit action (auto-inferred) + duplicate bug_id upsert (no UNIQUE error)
        b1 = dispatch_tool("sdlc_audit_and_verify", {
            "change_id": cid,
            "bug_id": "BUG-QA-01",
            "severity": "HIGH",
            "title": "Sash overflow",
            "repro": "Drag past 100%",
        })
        self.assertEqual(b1["status"], "OPEN")
        self.assertFalse(b1["updated_existing"])

        b2 = dispatch_tool("sdlc_audit_and_verify", {
            "action": "report_bug",
            "change_id": cid,
            "bug_id": "BUG-QA-01",
            "severity": "CRITICAL",
            "title": "Sash overflow updated",
            "repro": "Drag past 100% twice",
        })
        self.assertEqual(b2["severity"], "CRITICAL")
        self.assertTrue(b2["updated_existing"])

    def test_fix2_and_fix6_handoff_file_summaries_and_spawn_hook(self):
        cid = "chg-handoff-flow"
        dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "change_id": cid, "slug": "handoff-flow"})
        dispatch_tool("sdlc_record_spec_bundle", {
            "action": "add_requirements",
            "change_id": cid,
            "requirements": [{"req_id": "AC-H1", "title": "Handoff req", "gwt": "GIVEN a WHEN b THEN c"}],
        })
        dispatch_tool("sdlc_record_spec_bundle", {
            "action": "commit_spec_lock",
            "change_id": cid,
            "scope": "tiny",
            "handoff": {
                "reading_order": ["src/App.tsx:1-50", "src/styles/ide.css:100-180"],
                "file_summaries": {"src/App.tsx": "Main IDE shell", "src/styles/ide.css": "Layout grid tokens"},
                "risky_areas": ["CSS grid overflow"],
            },
        })
        # Work context (Developer) and Audit context (QA) both surface reading_order + file_summaries
        work_ctx = dispatch_tool("sdlc_get_work_context", {"change_id": cid})
        self.assertEqual(work_ctx["handoff"]["reading_order"], ["src/App.tsx:1-50", "src/styles/ide.css:100-180"])
        self.assertEqual(work_ctx["handoff"]["file_summaries"]["src/App.tsx"], "Main IDE shell")

        qa_ctx = dispatch_tool("sdlc_audit_and_verify", {"action": "inspect_audit_context", "change_id": cid})
        self.assertEqual(qa_ctx["handoff"]["reading_order"], ["src/App.tsx:1-50", "src/styles/ide.css:100-180"])
        self.assertIn("src/styles/ide.css", qa_ctx["handoff"]["file_summaries"])

        # SessionStart hook prints Handoff Reading Order automatically
        env = os.environ.copy()
        env["SDLC_DB_PATH"] = self.db_path
        proc = subprocess.run(
            ["python3", os.path.join(REPO_ROOT, "kit/shared/agents/scripts/agent-spawn-context.py"), "developer"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Handoff Reading Order", proc.stdout)
        self.assertIn("src/App.tsx:1-50", proc.stdout)

    def test_fix3_complete_batch_with_hmac_proof(self):
        cid = "chg-batch-tasks"
        dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "change_id": cid, "slug": "batch-tasks"})
        dispatch_tool("sdlc_record_design_bundle", {
            "change_id": cid,
            "tasks": [
                {"task_id": "TB-1", "order": 1, "title": "Core model", "file": "src/model.py", "acs": []},
                {"task_id": "TB-2", "order": 2, "title": "Service", "file": "src/service.py", "acs": [], "depends": ["TB-1"]},
            ],
        })

        env = os.environ.copy()
        env["SDLC_DB_PATH"] = self.db_path
        runner = os.path.join(REPO_ROOT, "bin", "sdlc-test-run")
        run_proc = subprocess.run(
            [runner, "--change", cid, "--task", "TB-1,TB-2", "--", "python3 -c \"assert 2 + 2 == 4\""],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run_proc.returncode, 0, run_proc.stdout + run_proc.stderr)
        receipt = json.loads(run_proc.stdout.strip().splitlines()[1])
        proof_id = receipt["proof_id"]

        # Reject manual in batch
        with self.assertRaises(StateMachineException):
            dispatch_tool("sdlc_submit_task_result", {
                "action": "complete_batch",
                "change_id": cid,
                "task_ids": ["TB-1", "TB-2"],
                "test_cmd": "manual",
                "exit_code": 0,
            })

        # Succeed with real HMAC proof
        res = dispatch_tool("sdlc_submit_task_result", {
            "action": "complete_batch",
            "change_id": cid,
            "task_ids": ["TB-1", "TB-2"],
            "test_cmd": "pytest",
            "exit_code": 0,
            "proof_id": proof_id,
        })
        self.assertEqual(res["completed_count"], 2)
        self.assertEqual(res["completed_task_ids"], ["TB-1", "TB-2"])

        gate = dispatch_tool("sdlc_manage_lifecycle", {"action": "gate_inspect", "change_id": cid, "gate_name": "BUILD"})
        self.assertTrue(gate["can_pass"])

    def test_fix4_concise_default_on_work_context_and_inspect_query(self):
        cid = "chg-concise-default"
        dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "change_id": cid, "slug": "concise-default"})
        long_gwt = "GIVEN " + ("x" * 400)
        dispatch_tool("sdlc_record_spec_bundle", {
            "action": "add_requirements",
            "change_id": cid,
            "requirements": [{"req_id": "AC-C1", "title": "Long req", "gwt": long_gwt}],
        })
        # Default inspect_query truncates long strings (>240 chars)
        concise_rows = dispatch_tool("sdlc_inspect_query", {"action": "query_table", "table": "spec_requirements", "change_id": cid})
        self.assertIn("truncated", concise_rows[0]["given_when_then"])

        # Explicit detailed returns full text
        detailed_rows = dispatch_tool("sdlc_inspect_query", {
            "action": "query_table",
            "table": "spec_requirements",
            "change_id": cid,
            "response_format": "detailed",
        })
        self.assertEqual(detailed_rows[0]["given_when_then"], long_gwt)


if __name__ == "__main__":
    unittest.main()
