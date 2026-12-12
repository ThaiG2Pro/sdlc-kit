import os
import sys
import shutil
import tempfile
import unittest

ENGINE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "kit", "shared", "engine"))
if ENGINE_DIR not in sys.path:
    sys.path.insert(0, ENGINE_DIR)

import db
import mcp_server
from state_machine import SDLCStateMachine


class TestBranchWorktreeDbIsolation(unittest.TestCase):
    def setUp(self):
        self.orig_env = os.environ.pop("SDLC_DB_PATH", None)
        self.orig_cwd = os.getcwd()
        self.tmp = tempfile.mkdtemp(prefix="sdlc_branch_test_")

    def tearDown(self):
        os.chdir(self.orig_cwd)
        if self.orig_env is not None:
            os.environ["SDLC_DB_PATH"] = self.orig_env
        else:
            os.environ.pop("SDLC_DB_PATH", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_git_repo(self, path: str, branch: str = "main"):
        os.makedirs(os.path.join(path, ".git"), exist_ok=True)
        with open(os.path.join(path, ".git", "HEAD"), "w", encoding="utf-8") as fh:
            fh.write(f"ref: refs/heads/{branch}\n")

    def test_env_override_takes_precedence(self):
        custom = os.path.join(self.tmp, "custom.db")
        os.environ["SDLC_DB_PATH"] = custom
        self.assertEqual(db.resolve_db_path(cwd=self.tmp), custom)

    def test_non_git_dir_falls_back_to_session_db(self):
        expected = os.path.join(self.tmp, ".sdlc", "session.db")
        self.assertEqual(db.resolve_db_path(cwd=self.tmp), expected)

    def test_branch_name_sanitization_and_subdir_resolution(self):
        repo = os.path.join(self.tmp, "repo")
        sub = os.path.join(repo, "src", "api")
        os.makedirs(sub, exist_ok=True)
        self._make_git_repo(repo, "feat/auth-v2")

        resolved = db.resolve_db_path(cwd=sub)
        expected = os.path.join(repo, ".sdlc", "branches", "feat__auth-v2.db")
        self.assertEqual(resolved, expected)

    def test_detached_head_resolution(self):
        repo = os.path.join(self.tmp, "repo_detached")
        os.makedirs(os.path.join(repo, ".git"), exist_ok=True)
        with open(os.path.join(repo, ".git", "HEAD"), "w", encoding="utf-8") as fh:
            fh.write("abcdef1234567890abcdef1234567890abcdef12\n")

        resolved = db.resolve_db_path(cwd=repo)
        expected = os.path.join(repo, ".sdlc", "branches", "detached-abcdef123456.db")
        self.assertEqual(resolved, expected)

    def test_mid_session_branch_switch_isolates_state(self):
        repo = os.path.join(self.tmp, "repo_switch")
        self._make_git_repo(repo, "feat/a")
        os.chdir(repo)

        # Create change on feat/a via mcp_server.get_db()
        conn_a = mcp_server.get_db()
        try:
            SDLCStateMachine(conn_a).change_init(change_id="chg-a", slug="feat-a", work_type="feature")
            conn_a.commit()
        finally:
            conn_a.close()

        # Switch branch mid-session to feat/b (pure .git/HEAD update)
        with open(os.path.join(repo, ".git", "HEAD"), "w", encoding="utf-8") as fh:
            fh.write("ref: refs/heads/feat/b\n")

        conn_b = mcp_server.get_db()
        try:
            rows = conn_b.execute("SELECT change_id FROM change_state").fetchall()
            self.assertEqual(rows, [], "Branch feat/b must NOT see changes from feat/a")
            SDLCStateMachine(conn_b).change_init(change_id="chg-b", slug="feat-b", work_type="feature")
            conn_b.commit()
        finally:
            conn_b.close()

        # Switch back to feat/a — chg-a is intact and chg-b is absent
        with open(os.path.join(repo, ".git", "HEAD"), "w", encoding="utf-8") as fh:
            fh.write("ref: refs/heads/feat/a\n")

        conn_a2 = mcp_server.get_db()
        try:
            ids = [r["change_id"] for r in conn_a2.execute("SELECT change_id FROM change_state").fetchall()]
            self.assertEqual(ids, ["chg-a"])
        finally:
            conn_a2.close()

    def test_linked_git_worktree_isolation(self):
        main_repo = os.path.join(self.tmp, "main_repo")
        wt_dir = os.path.join(self.tmp, "wt_feat_x")
        wt_gitdir = os.path.join(main_repo, ".git", "worktrees", "wt_feat_x")

        self._make_git_repo(main_repo, "main")
        os.makedirs(wt_gitdir, exist_ok=True)
        with open(os.path.join(wt_gitdir, "HEAD"), "w", encoding="utf-8") as fh:
            fh.write("ref: refs/heads/feat/x\n")

        os.makedirs(wt_dir, exist_ok=True)
        with open(os.path.join(wt_dir, ".git"), "w", encoding="utf-8") as fh:
            fh.write(f"gitdir: {wt_gitdir}\n")

        main_db = db.resolve_db_path(cwd=main_repo)
        wt_db = db.resolve_db_path(cwd=wt_dir)

        self.assertEqual(main_db, os.path.join(main_repo, ".sdlc", "branches", "main.db"))
        self.assertEqual(wt_db, os.path.join(wt_dir, ".sdlc", "branches", "feat__x.db"))
        self.assertNotEqual(main_db, wt_db)

    def test_legacy_session_db_auto_migrates_once_and_keeps_backup(self):
        repo = os.path.join(self.tmp, "repo_legacy")
        self._make_git_repo(repo, "main")

        # Seed a legacy .sdlc/session.db with an existing change
        legacy_path = os.path.join(repo, ".sdlc", "session.db")
        conn = db.init_db(legacy_path)
        try:
            SDLCStateMachine(conn).change_init(change_id="chg-legacy", slug="legacy-slug", work_type="feature")
            conn.commit()
        finally:
            conn.close()

        # First resolution on main should auto-migrate legacy_path -> branches/main.db
        main_db = db.resolve_db_path(cwd=repo)
        self.assertEqual(main_db, os.path.join(repo, ".sdlc", "branches", "main.db"))
        self.assertTrue(os.path.isfile(main_db))
        self.assertTrue(os.path.isfile(legacy_path), "Legacy session.db must remain as backup")

        conn_migrated = db.get_connection(main_db)
        try:
            ids = [r["change_id"] for r in conn_migrated.execute("SELECT change_id FROM change_state").fetchall()]
            self.assertEqual(ids, ["chg-legacy"])
        finally:
            conn_migrated.close()

        # Subsequent new branch should start clean (NOT re-copy legacy session.db)
        with open(os.path.join(repo, ".git", "HEAD"), "w", encoding="utf-8") as fh:
            fh.write("ref: refs/heads/feat/fresh\n")
        fresh_db = db.resolve_db_path(cwd=repo)
        self.assertFalse(os.path.exists(fresh_db), "New branch must NOT inherit legacy session.db once migrated")


if __name__ == "__main__":
    unittest.main()
