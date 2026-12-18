import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ENGINE_DIR = os.path.join(REPO_ROOT, "kit", "shared", "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

import mcp_server
from db import init_db
from services import SDLCServiceException, SDLCServices
from state_machine import SDLCStateMachine, StateMachineException


class TestMcpChunkyBundles(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "chunky.db")
        self.conn = init_db(self.db_path)
        self.sm = SDLCStateMachine(self.conn)
        self.srv = SDLCServices(self.conn)
        self.cid = self.sm.change_init(slug="chunky-flow", work_type="feature", rigor="lite")["change_id"]

    def tearDown(self):
        self.conn.close()
        self.tmpdir.cleanup()

    def _call(self, tool_name: str, args: dict):
        with patch.object(mcp_server, "get_db", side_effect=lambda *a, **kw: init_db(self.db_path)):
            return mcp_server._dispatch_tool_inner(tool_name, args)

    def test_pillar1_advance_gate_fail_closed_and_atomic_progression(self):
        # Fail-closed: advancing SPEC_LOCK before any ACs exist must raise and leave phase at S1
        with self.assertRaises(StateMachineException):
            self._call("sdlc_manage_lifecycle", {
                "action": "advance_gate",
                "change_id": self.cid,
                "gate_name": "SPEC_LOCK",
            })
        self.assertEqual(self.sm.change_get_state(self.cid)["current_phase"], "S1")

        # Record valid S2 bundle via Pillar 2 (auto-inferred action='record_bundle')
        spec_res = self._call("sdlc_record_spec_bundle", {
            "change_id": self.cid,
            "requirements": [
                {"req_id": "AC-001", "title": "Happy path", "gwt": "GIVEN X WHEN Y THEN Z", "tag": "CONFIRMED"},
                {"req_id": "AC-002", "title": "Error path", "gwt": "GIVEN bad WHEN Y THEN 400", "tag": "CONFIRMED"},
            ],
            "edge_cases": [
                {"category": "boundary", "scenario": "Empty input", "expected": "400", "mapped_ac": "AC-002"},
                {"category": "boundary", "scenario": "Max length", "expected": "200", "mapped_ac": "AC-001"},
                {"category": "permission", "scenario": "Wrong tenant", "expected": "403", "mapped_ac": "AC-002"},
            ],
            "threats": [
                {"threat_id": "T-01", "category": "Tampering", "description": "Forge payload", "mitigation": "HMAC", "mapped_ac": "AC-002"},
            ],
            "handoff": {
                "reading_order": ["src/app.py:1-50"],
                "file_summaries": {"src/app.py": "Main entrypoint"},
                "key_decisions": ["Use HMAC"],
                "risky_areas": ["Tenant check"],
            },
            "scope": "tiny",
            "commit_spec_lock": True,
        })
        self.assertEqual(spec_res["status"], "SPEC_BUNDLE_COMMITTED")
        self.assertEqual(spec_res["requirements_recorded"], 2)
        self.assertEqual(spec_res["edge_cases_recorded"], 3)
        self.assertEqual(spec_res["threats_recorded"], 1)
        self.assertTrue(spec_res["spec_locked"])
        self.assertTrue(spec_res["handoff_recorded"])

        # Now advance SPEC_LOCK -> auto-transitions to S3 in 1 call
        adv_s3 = self._call("sdlc_manage_lifecycle", {
            "action": "advance_gate",
            "change_id": self.cid,
            "gate_name": "SPEC_LOCK",
        })
        self.assertEqual(adv_s3["status"], "PASSED")
        self.assertEqual(adv_s3["current_phase"], "S3")
        self.assertTrue(adv_s3["transitioned"])

    def test_pillar2_spec_record_bundle_rolls_back_on_unclear_lock(self):
        with self.assertRaises(SDLCServiceException):
            self._call("sdlc_record_spec_bundle", {
                "action": "record_bundle",
                "change_id": self.cid,
                "requirements": [
                    {"req_id": "AC-BAD-1", "title": "Unclear item", "tag": "UNCLEAR"},
                ],
                "edge_cases": [
                    {"category": "boundary", "scenario": "Edge", "expected": "Err"},
                ],
                "commit_spec_lock": True,
            })
        # Verify full rollback: 0 requirements and 0 edge cases persisted
        self.assertEqual(len(self.srv.spec_list_requirements(self.cid)), 0)
        self.assertEqual(len(self.srv.spec_list_edge_cases(self.cid)), 0)

    def test_pillar3_and_pillar4_complete_batch_handoff_and_qa_audit_bundle(self):
        # Seed S2 + S3
        self._call("sdlc_record_spec_bundle", {
            "action": "record_bundle",
            "change_id": self.cid,
            "requirements": [{"req_id": "AC-001", "title": "Works", "tag": "CONFIRMED"}],
            "edge_cases": [
                {"category": "boundary", "scenario": "E1", "expected": "OK"},
                {"category": "boundary", "scenario": "E2", "expected": "OK"},
                {"category": "boundary", "scenario": "E3", "expected": "OK"},
            ],
            "scope": "tiny",
        })
        self._call("sdlc_manage_lifecycle", {"action": "advance_gate", "change_id": self.cid, "gate_name": "SPEC_LOCK"})

        self._call("sdlc_record_design_bundle", {
            "change_id": self.cid,
            "adrs": [{"adr_id": "ADR-01", "title": "Storage", "context": "Need DB", "options": ["SQLite", "JSON"], "chosen": "SQLite", "rationale": "ACID"}],
            "tasks": [
                {"task_id": "T1", "order": 1, "title": "Core", "file": "src/core.py", "acs": ["AC-001"], "depends": []},
                {"task_id": "T2", "order": 2, "title": "Tests", "file": "tests/test_core.py", "acs": ["AC-001"], "depends": ["T1"]},
            ],
        })
        self._call("sdlc_manage_lifecycle", {"action": "advance_gate", "change_id": self.cid, "gate_name": "DESIGN_REVIEW"})

        # Pillar 3: complete_batch without per-task 'start' + inline S4->S5 handoff
        proof = self.sm.record_test_proof(self.cid, "pytest tests/test_core.py", 0, tests_passed=2, task_id="T1")
        dev_res = self._call("sdlc_submit_task_result", {
            "action": "complete_batch",
            "change_id": self.cid,
            "task_ids": ["T1", "T2"],
            "test_cmd": "pytest tests/test_core.py",
            "test_output": "2 passed",
            "exit_code": 0,
            "proof_id": proof["proof_id"],
            "handoff": {
                "reading_order": ["src/core.py:1-40", "tests/test_core.py:1-30"],
                "file_summaries": {"src/core.py": "Implemented AC-001"},
                "risky_areas": ["None"],
            },
        })
        self.assertEqual(dev_res["status"], "COMPLETED")
        self.assertTrue(dev_res["handoff_recorded"])

        # Advance BUILD -> S5 in 1 call
        adv_s5 = self._call("sdlc_manage_lifecycle", {"action": "advance_gate", "change_id": self.cid, "gate_name": "BUILD"})
        self.assertEqual(adv_s5["current_phase"], "S5")

        # QA reads audit context and sees S4->S5 handoff
        qa_ctx = self._call("sdlc_audit_and_verify", {"action": "inspect_audit_context", "change_id": self.cid})
        self.assertEqual(qa_ctx["handoff"]["reading_order"], ["src/core.py:1-40", "tests/test_core.py:1-30"])

        # Pillar 4: QA submits entire audit bundle in 1 call (auto-inferred action)
        qa_res = self._call("sdlc_audit_and_verify", {
            "change_id": self.cid,
            "scenarios": [{"scenario_id": "TC-01", "mapped_ac": "AC-001", "title": "Happy", "steps": "Run", "expected": "Pass"}],
            "test_runs": [{"scenario_id": "TC-01", "status": "PASS"}],
            "bugs": [],
            "verification": {"scope": "module", "total": 2, "passed": 2, "failed": 0, "coverage": 95.0, "verdict": "GO", "notes": "Clean"},
        })
        self.assertEqual(qa_res["status"], "QA_AUDIT_BUNDLE_COMMITTED")
        self.assertEqual(qa_res["scenarios_recorded"], 1)
        self.assertEqual(qa_res["test_runs_recorded"], 1)
        self.assertTrue(qa_res["gate_qa"]["can_pass"])

        # Advance QA -> S6, then advance RELEASE -> READY_FOR_RELEASE
        adv_s6 = self._call("sdlc_manage_lifecycle", {"action": "advance_gate", "change_id": self.cid, "gate_name": "QA"})
        self.assertEqual(adv_s6["current_phase"], "S6")
        adv_rel = self._call("sdlc_manage_lifecycle", {"action": "advance_gate", "change_id": self.cid, "gate_name": "RELEASE"})
        self.assertEqual(adv_rel["status"], "PASSED")
        self.assertEqual(adv_rel["overall_status"], "READY_FOR_RELEASE")

    def test_pillar4_qa_audit_bundle_rolls_back_on_invalid_bug_severity(self):
        self.srv.spec_add_requirements_batch(self.cid, [{"req_id": "AC-001", "title": "Seed AC", "tag": "CONFIRMED"}])
        with self.assertRaises(StateMachineException):
            self._call("sdlc_audit_and_verify", {
                "action": "submit_audit_bundle",
                "change_id": self.cid,
                "scenarios": [{"scenario_id": "TC-ROLLBACK", "mapped_ac": "AC-001", "title": "S", "steps": "1", "expected": "2"}],
                "bugs": [{"bug_id": "BUG-BAD", "severity": "WARN", "classification": "LOGIC", "rca_phase": "S4", "title": "Bad", "repro": "x"}],
                "verification": {"verdict": "NO_GO", "total": 1, "passed": 0, "failed": 1},
            })
        self.assertEqual(len(self.srv.qa_list_test_scenarios(self.cid)), 0)
        self.assertEqual(len(self.srv.qa_list_bugs(self.cid)), 0)

    def test_dead_code_removed_from_lifecycle_and_schema_budget_compact(self):
        # complete_batch must NOT be accepted on sdlc_manage_lifecycle anymore
        with self.assertRaises(ValueError):
            self._call("sdlc_manage_lifecycle", {"action": "complete_batch", "change_id": self.cid})

        # Ensure static MCP TOOLS schema remains compact (< 21 KB JSON)
        schema_bytes = len(json.dumps(mcp_server.TOOLS).encode("utf-8"))
        self.assertLess(schema_bytes, 21000, f"MCP TOOLS schema grew too large: {schema_bytes} bytes")


if __name__ == "__main__":
    unittest.main()
