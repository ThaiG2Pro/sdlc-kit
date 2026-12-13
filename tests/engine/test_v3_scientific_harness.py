"""
Contract & Scientific Harness Verification Suite for SDLC Kit v3.0.
Tests:
1. CLI contract fixes (arch record-schema/endpoint, intake save-ticket/ui, role remember, qa report-bug).
2. 8th Chunky MCP tool `sdlc_record_design_bundle` + frozen ATDD Sprint Contract.
3. Anti-Self-Evaluation Bias: rejection of `test_cmd='manual'`, HMAC `proof_id`, Forward/Reverse regression proof.
4. OTel GenAI raw trace spans, PII/secret redaction, 3x anti-few-shot-rut drift alert, and `report_harness_problem`.
5. 4-Layer Agent Memory + offline `memory_dream` consolidation & stale pruning.
6. SkillAlchemy 3-Bucket `rule_admission_ledger` + Phase 6 `evolve_analyze_traces` Global Generalization Gate.
7. KV-Cache Prefix Stability (volatile timestamps stripped & deterministic key ordering).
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
from kit.shared.engine.mcp_server import dispatch_tool
from kit.shared.engine.services import SDLCServices, SDLCServiceException
from kit.shared.engine.state_machine import SDLCStateMachine, StateMachineException
from kit.shared.engine.telemetry import read_trace_spans, redact_secrets_and_pii


class TestV3ScientificHarness(unittest.TestCase):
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

    def test_default_model_tier_is_frontier_lean(self):
        res = dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "slug": "tier-check"})
        self.assertEqual(res["model_tier"], "frontier-lean")
        self.assertEqual(res["rigor"], "lite")

    def test_four_cli_contract_fixes(self):
        env = os.environ.copy()
        env["SDLC_DB_PATH"] = self.db_path
        cli_bin = os.path.join(REPO_ROOT, "bin", "sdlc-ctx")

        def run_cli(*args):
            p = subprocess.run([cli_bin, *args], env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, f"CLI failed: {p.stderr}")
            return json.loads(p.stdout)

        # 1. intake save-ticket + save-ui-screen
        tkt = run_cli("intake", "save-ticket", "--ticket-id", "T-900", "--slug", "checkout", "--subject", "Checkout V3", "--description", "Pay flow")
        self.assertEqual(tkt["status"], "SAVED")
        scr = run_cli("intake", "save-ui-screen", "--ticket-id", "T-900", "--screen-name", "Cart", "--purpose", "Review items", "--route", "/cart")
        self.assertEqual(scr["status"], "SAVED")

        # 2. arch record-schema (--entity + --schema) & record-endpoint (--summary)
        sch = run_cli("arch", "record-schema", "--change", "chg-T-900-checkout", "--entity", "orders", "--schema", '{"id":"uuid","total":"int"}')
        self.assertEqual(sch["table_name"], "orders")
        srv = SDLCServices(self.conn)
        stored_sch = srv.design_get_schema("chg-T-900-checkout", "orders")
        self.assertEqual(len(stored_sch["columns_json"]), 2)

        ep = run_cli("arch", "record-endpoint", "--change", "chg-T-900-checkout", "--method", "POST", "--path", "/api/orders", "--summary", "Create order")
        self.assertEqual(ep["path"], "/api/orders")

        # 3. role remember (valid role succeeds; missing role fails with actionable error)
        mem = run_cli("role", "remember", "--role", "developer", "--change", "chg-T-900-checkout", "--topic", "db", "--lesson", "Always use decimal for money")
        self.assertEqual(mem["role"], "developer")
        bad_mem = subprocess.run([cli_bin, "role", "remember", "--lesson", "no role"], env=env, capture_output=True, text=True)
        self.assertNotEqual(bad_mem.returncode, 0)
        self.assertIn("--role", bad_mem.stderr)

        # 4. qa report-bug default classification ('LOGIC' normalized to 'LOGIC-BUG')
        bug = run_cli("qa", "report-bug", "--change", "chg-T-900-checkout", "--bug-id", "BUG-99", "--title", "Rounding issue", "--repro", "1.1 + 2.2")
        self.assertEqual(bug["status"], "OPEN")

    def test_design_bundle_sprint_contract_and_prefix_stability(self):
        cid = "chg-design-bundle"
        dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "change_id": cid, "slug": "design-bundle"})
        dispatch_tool("sdlc_record_spec_bundle", {
            "action": "add_requirements",
            "change_id": cid,
            "requirements": [{"req_id": "AC-001", "title": "Create item", "gwt": "GIVEN valid payload WHEN POST THEN 201"}],
        })
        res = dispatch_tool("sdlc_record_design_bundle", {
            "change_id": cid,
            "adrs": [{"adr_id": "ADR-01", "title": "Storage", "options": ["SQLite", "Postgres"], "chosen": "SQLite", "rationale": "Embedded"}],
            "schemas": [{"table_name": "items", "columns": [{"name": "id", "type": "int"}]}],
            "endpoints": [{"method": "POST", "path": "/items", "error_codes": ["400"]}],
            "tasks": [{"task_id": "T1", "order": 1, "title": "Add item model", "file": "src/items.py", "acs": ["AC-001"]}],
            "verification_commands": ["pytest tests/test_items.py"],
        })
        self.assertEqual(res["status"], "DESIGN_BUNDLE_RECORDED")
        self.assertEqual(res["tasks_recorded"], 1)
        self.assertEqual(res["sprint_contract"]["status"], "CONTRACT_LOCKED")

        # Prefix stability: work context strips volatile timestamps by default and appends recitation
        ctx1 = dispatch_tool("sdlc_get_work_context", {"change_id": cid})
        ctx2 = dispatch_tool("sdlc_get_work_context", {"change_id": cid})
        self.assertEqual(json.dumps(ctx1, sort_keys=True), json.dumps(ctx2, sort_keys=True))
        self.assertNotIn("created_at", json.dumps(ctx1))
        self.assertIn("recitation", ctx1)
        self.assertIsNotNone(ctx1["sprint_contract"])

    def test_deterministic_test_proof_and_forward_reverse_bugfix(self):
        cid = "chg-proof-gate"
        dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "change_id": cid, "slug": "proof-gate"})
        dispatch_tool("sdlc_record_design_bundle", {
            "change_id": cid,
            "tasks": [{"task_id": "T1", "order": 1, "title": "Core logic", "file": "src/core.py", "acs": []}],
        })
        dispatch_tool("sdlc_submit_task_result", {"action": "start", "change_id": cid, "task_id": "T1"})

        # 1. Self-declared 'manual' or missing exit_code MUST be rejected
        with self.assertRaises(StateMachineException):
            dispatch_tool("sdlc_submit_task_result", {"action": "complete", "change_id": cid, "task_id": "T1"})
        with self.assertRaises(StateMachineException):
            dispatch_tool("sdlc_submit_task_result", {
                "action": "complete", "change_id": cid, "task_id": "T1", "test_cmd": "manual", "exit_code": 0
            })
        with self.assertRaises(StateMachineException):
            dispatch_tool("sdlc_submit_task_result", {
                "action": "complete", "change_id": cid, "task_id": "T1", "test_cmd": "pytest", "exit_code": 0, "proof_id": "PRF-FAKE"
            })

        # 2. Real execution via bin/sdlc-test-run generates valid HMAC proof_id
        env = os.environ.copy()
        env["SDLC_DB_PATH"] = self.db_path
        runner = os.path.join(REPO_ROOT, "bin", "sdlc-test-run")
        run_proc = subprocess.run(
            [runner, "--change", cid, "--task", "T1", "--", "python3 -c \"assert 1 + 1 == 2\""],
            env=env, capture_output=True, text=True
        )
        self.assertEqual(run_proc.returncode, 0, run_proc.stdout + run_proc.stderr)
        lines = run_proc.stdout.strip().splitlines()
        self.assertEqual(len(lines), 2)  # Reversible compaction: strictly 2 lines on PASS
        receipt = json.loads(lines[1])
        proof_id = receipt["proof_id"]

        done = dispatch_tool("sdlc_submit_task_result", {
            "action": "complete",
            "change_id": cid,
            "task_id": "T1",
            "test_cmd": "pytest",
            "exit_code": 0,
            "proof_id": proof_id,
        })
        self.assertEqual(done["status"], "COMPLETED")
        self.assertEqual(done["proof_id"], proof_id)

        # 3. Forward/Reverse proof verification for bugfix
        dispatch_tool("sdlc_audit_and_verify", {
            "action": "report_bug", "change_id": cid, "bug_id": "BUG-1", "severity": "HIGH", "title": "Off by one"
        })
        sm = SDLCStateMachine(self.conn)
        bad_red = sm.record_test_proof(cid, "pytest test_bug.py", exit_code=0, proof_kind="REGRESSION_RED")
        good_red = sm.record_test_proof(cid, "pytest test_bug.py", exit_code=1, proof_kind="REGRESSION_RED")
        good_green = sm.record_test_proof(cid, "pytest test_bug.py", exit_code=0, proof_kind="REGRESSION_GREEN")

        # Passing exit_code=0 for REGRESSION_RED must fail (test didn't fail pre-fix!)
        with self.assertRaises(StateMachineException):
            dispatch_tool("sdlc_audit_and_verify", {
                "action": "submit_bug_fix",
                "change_id": cid,
                "bug_id": "BUG-1",
                "regression_test_name": "test_off_by_one",
                "red_proof_id": bad_red["proof_id"],
                "green_proof_id": good_green["proof_id"],
            })

        fixed = dispatch_tool("sdlc_audit_and_verify", {
            "action": "submit_bug_fix",
            "change_id": cid,
            "bug_id": "BUG-1",
            "regression_test_name": "test_off_by_one",
            "red_proof_id": good_red["proof_id"],
            "green_proof_id": good_green["proof_id"],
        })
        self.assertTrue(fixed["forward_reverse_verified"])

    def test_otel_traces_pii_redaction_drift_alert_and_memory_dream(self):
        # 1. Secret redaction
        raw = "Connect postgres://admin:SuperSecret99@db.internal:5432/app with Bearer eyJhbGciOiJIUzI1NiJ9.eyJ1IjoxfQ.sig12345"
        clean = redact_secrets_and_pii(raw)
        self.assertNotIn("SuperSecret99", clean)
        self.assertNotIn("eyJhbGci", clean)
        self.assertIn("[REDACTED", clean)

        # 2. 3x consecutive error triggers anti-few-shot-rut drift warning + OTel spans persisted
        cid = "chg-trace-test"
        dispatch_tool("sdlc_manage_lifecycle", {"action": "init", "change_id": cid, "slug": "trace-test"})
        last_err = ""
        for _ in range(3):
            try:
                dispatch_tool("sdlc_manage_lifecycle", {"action": "transition", "change_id": cid, "phase": "S4", "actor_role": "orchestrator"})
            except Exception as exc:
                last_err = str(exc)
        self.assertTrue(
            any(tag in last_err for tag in ("LOOP_DRIFT_ALERT", "PATTERN_BREAK_REQUIRED", "CIRCUIT_BREAKER_WARNING")),
            f"Expected anti-rut drift hint on 3rd identical error, got: {last_err}",
        )
        spans = read_trace_spans(cid)
        self.assertGreaterEqual(len(spans), 4)

        # 3. Harness Problem Report circuit breaker at 3 occurrences
        for i in range(1, 4):
            inc = dispatch_tool("sdlc_manage_lifecycle", {
                "action": "report_harness_problem",
                "change_id": cid,
                "category": "ENV_BROKEN",
                "reason": "Docker daemon unreachable with password=mysecretpass",
            })
            if i == 3:
                self.assertEqual(inc["circuit_breaker"], "HALT_AND_ESCALATE")

        # 4. 2-Stage 4-Layer Memory Dreaming (Script Prep -> LLM Wiki Persist) + SkillAlchemy Admission + Trace Evolution
        srv = SDLCServices(self.conn)
        srv.memory_writeback("developer", "chg-1", "migrations", "Set lock_timeout = 3s on Postgres migrations")
        srv.memory_writeback("developer", "chg-2", "migrations", "Always guard ALTER TABLE with lock_timeout")
        srv.memory_writeback("developer", "chg-old", "legacy", "Check src/deleted_nonexistent_file_xyz.py before editing")
        dream_prep = srv.memory_dream_prepare(repo_root=REPO_ROOT)
        self.assertEqual(dream_prep["mode"], "STAGE1_PREP_FOR_LLM_DREAMER")
        self.assertEqual(dream_prep["stale_pruned"], 1)
        self.assertEqual(len(dream_prep["promotion_candidates"]), 1)
        self.assertEqual(dream_prep["topics_pending_llm_synthesis"], 1)
        pkt = dream_prep["synthesis_packets"][0]
        saved_wiki = srv.memory_wiki_put(
            role=pkt["role"],
            domain_tag=pkt["domain_tag"],
            consolidated_markdown="Always set lock_timeout=3s before ALTER TABLE in Postgres migrations.",
            source_note_ids=pkt["all_source_note_ids"],
        )
        self.assertEqual(saved_wiki["status"], "WIKI_SAVED")
        self.assertEqual(saved_wiki["occurrence_count"], 2)
        digest = srv.memory_get_injected_digest("developer")
        self.assertTrue(any("migrations x2" in d for d in digest))

        # Admission gate blocks empty provenance
        with self.assertRaises(SDLCServiceException):
            srv.admission_record_rule("R-1", "AGENTS.md", "GENERAL_RULE", "LIVE_CMD_PROBE", "", "Cannot infer", "Rule")
        adm = srv.admission_record_rule(
            "R-1", "AGENTS.md", "GENERAL_RULE", "LIVE_CMD_PROBE",
            "npm test exit 0", "Custom monorepo test flag not in README", "Use npm test -- --bail"
        )
        self.assertEqual(adm["status"], "ADMITTED")

        # Loop-2 User Dashboard (`retro status`) + 2-Stage Meta-Harness Evolution (Evidence Prep + Generalization Gate)
        rstat = srv.retro_status(repo_root=REPO_ROOT)
        self.assertGreaterEqual(rstat["global_summary"]["total_error_spans"], 3)
        evo = srv.evolve_prepare_evidence(cid, first_person_feedback="Hit repeated gate prerequisite block")
        self.assertEqual(evo["mode"], "STAGE1_RAW_EVIDENCE_FOR_LLM_EVOLVER")
        self.assertGreaterEqual(evo["error_spans_count"], 3)
        self.assertTrue(os.path.isfile(evo["evidence_packet_file"]))
        # Generalization Gate rejects overfitted proposal referencing change_id, passes generic fix
        bad_gate = srv.evolve_validate_proposal(f"Add workaround specifically for {cid}", change_id=cid)
        self.assertEqual(bad_gate["status"], "REJECTED_OVERFITTED")
        good_gate = srv.evolve_validate_proposal("Add pre-gate prerequisite check before phase transition.", change_id=cid)
        self.assertEqual(good_gate["status"], "PASSED_FOR_HUMAN_REVIEW")


if __name__ == "__main__":
    unittest.main()
