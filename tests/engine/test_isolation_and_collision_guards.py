import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ENGINE_DIR = os.path.join(REPO_ROOT, "kit", "shared", "engine")
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

from db import init_db
from services import SDLCServiceException, SDLCServices
from state_machine import SDLCStateMachine


class TestIsolationAndCollisionGuards(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "shared_branch.db")
        self.conn = init_db(self.db_path)
        self.sm = SDLCStateMachine(self.conn)
        self.srv = SDLCServices(self.conn)
        self.c1 = self.sm.change_init(slug="first-feat", work_type="feature", rigor="lite")["change_id"]
        self.c2 = self.sm.change_init(slug="second-feat", work_type="feature", rigor="lite")["change_id"]

    def tearDown(self):
        self.conn.close()
        self.tmpdir.cleanup()

    def test_all_six_tables_block_cross_change_overwrite_and_preserve_first_change(self):
        # Seed Change 1 across all 6 tables
        self.srv.spec_record_bundle(
            self.c1,
            requirements=[{"req_id": "AC-001", "title": "C1 Original AC", "tag": "CONFIRMED"}],
            threats=[{"threat_id": "T-01", "category": "Spoofing", "description": "C1 threat", "mitigation": "m"}],
            commit_spec_lock=False,
        )
        self.srv.design_record_bundle(
            self.c1,
            components=[{"component_id": "COMP-01", "name": "C1Comp", "layer": "application"}],
            tasks=[{"task_id": "T1", "order": 1, "title": "C1 Task", "file": "src/a.py", "acs": ["AC-001"]}],
            lock_sprint_contract=False,
        )
        self.srv.qa_create_scenarios_batch(
            self.c1,
            [{"scenario_id": "TC-01", "mapped_ac": "AC-001", "title": "C1 Scenario", "steps": "s", "expected": "e"}],
        )
        self.srv.intake_save_ui_screen(
            self.c1, "SCR-01", "Login", "Auth", "/login", None, "std", "[]", "[]"
        )

        # Change 2 colliding on each of the 6 tables must raise SDLCServiceException (NOT silently overwrite C1!)
        with self.assertRaises(SDLCServiceException) as e_req:
            self.srv.spec_record_bundle(
                self.c2, requirements=[{"req_id": "AC-001", "title": "C2 Overwrite", "tag": "CONFIRMED"}], commit_spec_lock=False
            )
        self.assertIn(self.c1, str(e_req.exception))

        with self.assertRaises(SDLCServiceException) as e_thr:
            self.srv.spec_add_stride_threat("T-01", self.c2, "Tampering", "C2", "m")
        self.assertIn(self.c1, str(e_thr.exception))

        with self.assertRaises(SDLCServiceException) as e_comp:
            self.srv.design_add_component(self.c2, "COMP-01", "C2Comp", "application", "r")
        self.assertIn(self.c1, str(e_comp.exception))

        with self.assertRaises(SDLCServiceException) as e_task:
            self.srv.design_record_bundle(
                self.c2,
                tasks=[{"task_id": "T1", "order": 1, "title": "C2 Task", "file": "src/b.py", "acs": []}],
                lock_sprint_contract=False,
            )
        self.assertIn(self.c1, str(e_task.exception))

        # Seed valid AC for C2 so scenario collision is tested directly
        self.srv.spec_add_requirement(self.c2, "AC-C2-001", "AC", "CONFIRMED", "C2 AC")
        with self.assertRaises(SDLCServiceException) as e_scen:
            self.srv.qa_submit_audit_bundle(
                self.c2,
                scenarios=[{"scenario_id": "TC-01", "mapped_ac": "AC-C2-001", "title": "C2 Scen", "steps": "s", "expected": "e"}],
            )
        self.assertIn(self.c1, str(e_scen.exception))

        with self.assertRaises(SDLCServiceException) as e_scr:
            self.srv.intake_save_ui_screen(
                self.c2, "SCR-01", "Other", "Other", "/other", None, "std", "[]", "[]"
            )
        self.assertIn(self.c1, str(e_scr.exception))

        # Verify C1's original AC-001 & T1 were completely untouched
        self.assertEqual(self.srv.spec_get_requirement("AC-001")["title"], "C1 Original AC")
        self.assertEqual(self.srv.task_list_all(self.c1)[0]["title"], "C1 Task")

    def test_mapped_ac_validation_prevents_cryptic_fk_errors(self):
        self.srv.spec_add_requirement(self.c1, "AC-UI-001", "AC", "CONFIRMED", "UI AC")

        # 1. Beyond-spec QA destructive scenario with empty mapped_ac auto-falls back safely (no FK crash!)
        res = self.srv.qa_submit_audit_bundle(
            self.c1,
            scenarios=[{"scenario_id": "TC-DESTRUCT-01", "mapped_ac": "", "title": "Fuzz PTY", "steps": "fuzz", "expected": "no crash"}],
        )
        self.assertEqual(res["scenarios_recorded"], 1)

        # 2. Invalid mapped_ac gives actionable error listing valid req_ids (NOT cryptic FOREIGN KEY constraint failed)
        with self.assertRaises(SDLCServiceException) as e_bad:
            self.srv.qa_submit_audit_bundle(
                self.c1,
                scenarios=[{"scenario_id": "TC-BAD-01", "mapped_ac": "AC-999", "title": "Bad", "steps": "s", "expected": "e"}],
            )
        self.assertIn("AC-UI-001", str(e_bad.exception))

        # 3. Empty mapped_ac="" in edge_cases and threats normalizes to None cleanly (no FK crash!)
        spec_res = self.srv.spec_record_bundle(
            self.c1,
            edge_cases=[{"category": "boundary", "scenario": "Empty", "expected": "400", "mapped_ac": ""}],
            threats=[{"threat_id": "TH-UI-01", "category": "Spoofing", "description": "d", "mitigation": "m", "mapped_ac": ""}],
            commit_spec_lock=False,
        )
        self.assertEqual(spec_res["edge_cases_recorded"], 1)
        self.assertEqual(spec_res["threats_recorded"], 1)

    def test_non_dict_bundle_items_raise_clear_service_exception(self):
        with self.assertRaises(SDLCServiceException) as ctx:
            self.srv.spec_record_bundle(self.c1, requirements=[0], commit_spec_lock=False)
        self.assertIn("JSON object", str(ctx.exception))

    def test_orchestration_skill_enforces_step0_git_branch_isolation(self):
        with open(os.path.join(REPO_ROOT, "kit", "shared", "skills", "sdlc-orchestration-core", "SKILL.md"), "r", encoding="utf-8") as f:
            skill_txt = f.read()
        self.assertIn("Step 0: Git Branch / Worktree Isolation", skill_txt)
        self.assertIn("git switch -c", skill_txt)


if __name__ == "__main__":
    unittest.main()
