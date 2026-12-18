import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENGINE_DIR = os.path.join(REPO_ROOT, "kit", "shared", "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

import db
import mcp_server
from services import SDLCServices
from state_machine import SDLCStateMachine


def _load_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestResearchAlignmentPatches(unittest.TestCase):
    def test_paired_eval_per_task_metrics_and_variance(self):
        mod = _load_module(
            os.path.join(REPO_ROOT, ".harness", "evals", "run_paired_eval.py"),
            "run_paired_eval_mod",
        )
        # Task A passes 2/2 (pass@1=1, pass^2=1, var=0); Task B fails 0/2 (pass@1=0, pass^2=0, var=0)
        trials = [
            {"task_id": "T1", "split": "dev", "passed": True, "policy_violated": False, "duration_s": 1.0},
            {"task_id": "T1", "split": "dev", "passed": True, "policy_violated": False, "duration_s": 1.0},
            {"task_id": "T2", "split": "holdout", "passed": False, "policy_violated": False, "duration_s": 2.0},
            {"task_id": "T2", "split": "holdout", "passed": False, "policy_violated": False, "duration_s": 2.0},
        ]
        s = mod._summarize_arm(trials, k_trials=2)
        self.assertEqual(s["tasks"], 2)
        self.assertAlmostEqual(s["avg_at_k"], 0.5)
        self.assertAlmostEqual(s["pass_at_1"], 0.5)
        self.assertAlmostEqual(s["pass_pow_k"], 0.5)
        self.assertAlmostEqual(s["pass_variance"], 0.0)
        self.assertAlmostEqual(s["avg_duration_per_success_s"], 3.0)

        splits = mod._summarize_splits(trials, k_trials=2)
        self.assertEqual(splits["dev"]["pass_pow_k"], 1.0)
        self.assertEqual(splits["holdout"]["pass_pow_k"], 0.0)

    def test_cursor_hooks_emit_agent_message_on_deny(self):
        cases = [
            (
                "kit/shared/agents/scripts/check-write-path.py",
                {"hook_event_name": "preToolUse", "agent_type": "analyst", "tool_input": {"file_path": "src/app.py"}},
            ),
            (
                "kit/shared/agents/scripts/check-shell-command.py",
                {"hook_event_name": "beforeShellExecution", "agent_type": "qa", "command": "rm -rf build"},
            ),
            (
                "kit/shared/agents/scripts/check-read-and-secrets.py",
                {"hook_event_name": "preToolUse", "agent_type": "developer", "tool_input": {"file_path": ".env.production"}},
            ),
        ]
        for rel, payload in cases:
            proc = subprocess.run(
                ["python3", os.path.join(REPO_ROOT, rel)],
                input=json.dumps(payload),
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2, f"{rel} should exit 2 on Cursor deny")
            body = json.loads(proc.stdout.strip())
            self.assertEqual(body.get("permission"), "deny")
            self.assertTrue(body.get("agent_message"), f"{rel} missing agent_message")

    def test_codex_config_keeps_skill_descriptions_visible(self):
        with open(os.path.join(REPO_ROOT, "kit", "targets", "codex", "config.toml"), "r", encoding="utf-8") as fh:
            cfg = fh.read()
        self.assertIn("omit_skill_descriptions = false", cfg)

    def test_evolve_validate_proposal_preserve_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.init_db(os.path.join(tmp, "test.db"))
            try:
                srv = SDLCServices(conn)
                missing = srv.evolve_validate_proposal(
                    "Generalize hook guard for all roles.",
                    change_id="chg-99",
                    require_delta_ledger=True,
                )
                self.assertEqual(missing["status"], "REJECTED_MISSING_DELTA_LEDGER")
                self.assertFalse(missing["passed"])

                complete = srv.evolve_validate_proposal(
                    "## Replayable Evidence Card\nSource: `.sdlc/traces/session.jsonl`\n\n"
                    "## Preserve Ledger\n- Must not regress existing write-fence hooks.\n\n"
                    "```diff\n- old\n+ new\n```\n",
                    change_id="chg-99",
                    require_delta_ledger=True,
                )
                self.assertEqual(complete["status"], "PASSED_FOR_HUMAN_REVIEW")
                self.assertTrue(complete["passed"])
                self.assertTrue(complete["delta_audit"]["has_evidence_card"])
                self.assertTrue(complete["delta_audit"]["has_preserve_ledger"])
            finally:
                conn.close()

    def test_mcp_response_format_concise_and_actionable_errors(self):
        # Verify strict nested schema + response_format enum present in TOOLS
        tool_map = {t["name"]: t for t in mcp_server.TOOLS}
        self.assertIn("response_format", tool_map["sdlc_get_work_context"]["inputSchema"]["properties"])
        self.assertIn("response_format", tool_map["sdlc_inspect_query"]["inputSchema"]["properties"])
        req_items = tool_map["sdlc_record_spec_bundle"]["inputSchema"]["properties"]["requirements"]["items"]
        self.assertIn("properties", req_items)
        self.assertIn("required", req_items)

        # Verify _compact_value trims empty keys & long strings
        compacted = mcp_server._compact_value({"a": "", "b": [], "c": "x" * 300, "d": "ok"})
        self.assertNotIn("a", compacted)
        self.assertNotIn("b", compacted)
        self.assertIn("truncated", compacted["c"])
        self.assertEqual(compacted["d"], "ok")

        # Verify actionable error formatting
        err_txt = mcp_server._format_actionable_error(
            "sdlc_submit_task_result", {"action": "complete"}, ValueError("Missing explicit 'exit_code'")
        )
        self.assertIn("ERROR:", err_txt)
        self.assertIn("Next step:", err_txt)
        self.assertIn("bin/sdlc-test-run", err_txt)

    def test_all_core_skills_have_u_curve_and_rationalization_tables(self):
        core_skills = [
            "spec-craft", "design-audit", "build-verify", "qa-verify",
            "sdlc-orchestration-core", "sprint-retro", "sdlc-harness-forge",
        ]
        for sk in core_skills:
            p = os.path.join(REPO_ROOT, ".agents", "skills", sk, "SKILL.md")
            with open(p, "r", encoding="utf-8") as fh:
                txt = fh.read()
            self.assertIn("Opening Contract & Hard Invariants", txt, f"{sk} missing Primacy Opening Contract")
            self.assertIn("Rationalization Counters & Red Flags", txt, f"{sk} missing Rationalization Table")
            self.assertIn("Falsifiable Definition of Done", txt, f"{sk} missing Recency Falsifiable DoD")


if __name__ == "__main__":
    unittest.main()
