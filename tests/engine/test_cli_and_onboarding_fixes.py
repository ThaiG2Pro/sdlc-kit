import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ENGINE_DIR = os.path.join(REPO_ROOT, "kit", "shared", "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

import cli
from db import init_db
from services import SDLCServiceException, SDLCServices


class TestCliAndOnboardingFixes(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.conn = init_db(self.db_path)
        self.srv = SDLCServices(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmpdir.cleanup()

    def test_parse_args_handles_dash_prefixed_values_and_equals(self):
        domain, action, flags = cli.parse_args([
            "sdlc-ctx", "admission", "record",
            "--rule-id", "R-CLI-001",
            "--reason", "--session-id errors on existing UUIDs",
            "--description", "- Bullet 1\n- Bullet 2",
            "--bucket=SCOPED_REFERENCE",
            "--json",
        ])
        self.assertEqual(domain, "admission")
        self.assertEqual(action, "record")
        self.assertEqual(flags["rule_id"], "R-CLI-001")
        self.assertEqual(flags["reason"], "--session-id errors on existing UUIDs")
        self.assertEqual(flags["description"], "- Bullet 1\n- Bullet 2")
        self.assertEqual(flags["bucket"], "SCOPED_REFERENCE")
        self.assertIs(flags["json"], True)

    def test_parse_args_trailing_value_flag_is_empty_string_not_bool(self):
        _, _, flags = cli.parse_args(["sdlc-ctx", "admission", "record", "--reason"])
        self.assertEqual(flags["reason"], "")
        self.assertNotIsInstance(flags["reason"], bool)

    def test_parse_args_json_flag_accepts_payload_or_boolean(self):
        _, _, flags_payload = cli.parse_args(["sdlc-ctx", "spec", "add-req-batch", "--json", '[{"id":"R1"}]'])
        self.assertEqual(flags_payload["json"], '[{"id":"R1"}]')
        _, _, flags_bool = cli.parse_args(["sdlc-ctx", "retro", "status", "--json"])
        self.assertIs(flags_bool["json"], True)

    def test_subcommand_help_exits_zero_with_flag_docs(self):
        for cmd in (
            ["bin/sdlc-ctx", "admission", "--help"],
            ["bin/sdlc-ctx", "admission", "record", "--help"],
            ["bin/sdlc-ctx", "intake", "--help"],
            ["bin/sdlc-ctx", "knowledge", "--help"],
        ):
            proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, f"{cmd} failed: {proc.stderr}")
            if "admission" in cmd:
                self.assertIn("--rule-id", proc.stdout)
                self.assertIn("--provenance-ref", proc.stdout)
                self.assertIn("--reason", proc.stdout)
                self.assertIn("SCOPED_REFERENCE", proc.stdout)
            if "intake" in cmd:
                self.assertIn("save-ticket", proc.stdout)
                self.assertIn("save-ui-screen", proc.stdout)

    def test_admission_record_cli_with_dash_reason_and_aliases(self):
        proc = subprocess.run(
            [
                "bin/sdlc-ctx", "admission", "record",
                "--db", self.db_path,
                "--rule", "R-CMD-001",
                "--target", "context/stack.md",
                "--bucket", "SCOPED_REFERENCE",
                "--provenance", "live_probe:exit_0",
                "--why", "--session-id errors on existing UUIDs",
                "--summary", "Pass --resume for existing sessions",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "ADMITTED")
        self.assertEqual(data["rule_id"], "R-CMD-001")

        rows = self.srv.admission_list_rules()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["non_inferable_reason"], "--session-id errors on existing UUIDs")

    def test_admission_record_error_messages_mention_cli_flags(self):
        with self.assertRaises(SDLCServiceException) as ctx1:
            self.srv.admission_record_rule("R1", "AGENTS.md", "VERIFIED_CMD", "LIVE_CMD_PROBE", "ref", "why", "sum")
        self.assertIn("--bucket", str(ctx1.exception))

        with self.assertRaises(SDLCServiceException) as ctx2:
            self.srv.admission_record_rule("R1", "AGENTS.md", "GENERAL_RULE", "LIVE_CMD_PROBE", "", "why", "sum")
        self.assertIn("--provenance-ref", str(ctx2.exception))

        with self.assertRaises(SDLCServiceException) as ctx3:
            self.srv.admission_record_rule("R1", "AGENTS.md", "GENERAL_RULE", "LIVE_CMD_PROBE", "ref", True, "sum")
        self.assertIn("--reason", str(ctx3.exception))

    def test_intake_save_ticket_dash_description_and_get_summary_by_ticket_id(self):
        proc = subprocess.run(
            [
                "bin/sdlc-ctx", "intake", "save-ticket",
                "--db", self.db_path,
                "--ticket-id", "RED-42",
                "--slug", "login-fix",
                "--subject", "- Fix login edge case",
                "--description", "- Reproduce with empty email\n- Expect 400",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

        summary_proc = subprocess.run(
            ["bin/sdlc-ctx", "intake", "get-summary", "--db", self.db_path, "--ticket-id", "RED-42"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(summary_proc.returncode, 0, summary_proc.stderr)
        summary = json.loads(summary_proc.stdout)
        self.assertIsNotNone(summary["ticket"])
        self.assertEqual(summary["ticket"]["ticket_id"], "RED-42")
        self.assertEqual(summary["ticket"]["description"], "- Reproduce with empty email\n- Expect 400")

    def _write_minimal_context(self, root_dir: str, conventions_md: str):
        ctx_dir = os.path.join(root_dir, "context")
        os.makedirs(ctx_dir, exist_ok=True)
        files = {
            "project.md": "# Project\nCLI tool.\n",
            "stack.md": "# Stack\n- **Language**: Python 3\n- **Web/App framework**: N/A\n- **Database**: SQLite\n- **ORM / data layer**: stdlib sqlite3\n- **Test framework**: unittest\n- **Coverage gate**: 80%\n- **Package manager**: none\n",
            "conventions.md": conventions_md,
            "architecture.md": "# Architecture\nSingle-process CLI.\n",
            "glossary.md": "# Glossary\nGreenfield — terms TBD\n",
            "legacy-ref.md": "# Legacy Ref\nNone.\n",
        }
        for fname, body in files.items():
            with open(os.path.join(ctx_dir, fname), "w", encoding="utf-8") as f:
                f.write(body)

    def test_context_check_allows_non_http_and_blocks_shallow_http(self):
        script = os.path.join(REPO_ROOT, "bin", "lib", "context-check.mjs")

        # 1. Non-HTTP with explicit N/A in HTTP Status Policy -> PASS
        d1 = os.path.join(self.tmpdir.name, "non_http_na")
        self._write_minimal_context(d1, "# Conventions\n\n## HTTP Status Policy\nN/A — no HTTP layer (CLI tool).\n")
        p1 = subprocess.run(["node", script, d1], capture_output=True, text=True, timeout=10)
        self.assertEqual(p1.returncode, 0, p1.stdout + p1.stderr)

        # 2. Non-HTTP with Exit Code Policy instead of HTTP Status Policy -> PASS
        d2 = os.path.join(self.tmpdir.name, "non_http_exit")
        self._write_minimal_context(d2, "# Conventions\n\n## Exit Code Policy\nExit 0 on success, 1 on validation error.\n")
        p2 = subprocess.run(["node", script, d2], capture_output=True, text=True, timeout=10)
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)

        # 3. Shallow HTTP Status Policy (no concrete semantics and no N/A) -> FAIL
        d3 = os.path.join(self.tmpdir.name, "shallow_http")
        self._write_minimal_context(d3, "# Conventions\n\n## HTTP Status Policy\nReturn appropriate responses.\n")
        p3 = subprocess.run(["node", script, d3], capture_output=True, text=True, timeout=10)
        self.assertEqual(p3.returncode, 1, p3.stdout + p3.stderr)

        # 4. Missing both HTTP Status Policy and non-HTTP declaration -> FAIL
        d4 = os.path.join(self.tmpdir.name, "missing_http")
        self._write_minimal_context(d4, "# Conventions\n\n## Naming\nUse snake_case.\n")
        p4 = subprocess.run(["node", script, d4], capture_output=True, text=True, timeout=10)
        self.assertEqual(p4.returncode, 1, p4.stdout + p4.stderr)

    def test_forensics_quick_mode(self):
        proc = subprocess.run(
            ["bin/sdlc-forensics", "--repo", REPO_ROOT, "--quick"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertIs(data["quick"], True)
        self.assertEqual(data["workspace_trace_signals"].get("skipped"), "quick_mode")


if __name__ == "__main__":
    unittest.main()
