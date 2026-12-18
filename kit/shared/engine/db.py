"""
SQLite Database Connection & Schema Manager for SDLC Context Engine.
Zero external dependencies (uses standard library `sqlite3`).

Branch & Worktree Isolation:
- Resolves DB dynamically from the active git worktree root + current git branch
  via pure-Python `.git/HEAD` inspection (<0.1ms, zero subprocess forks):
      <worktree_root>/.sdlc/branches/<sanitized-branch>.db
- Respects explicit `SDLC_DB_PATH` env var override when set.
- Safely auto-migrates legacy `<worktree_root>/.sdlc/session.db` on first run
  via atomic SQLite `.backup()` (leaving the legacy file intact as a backup).
"""

import os
import re
import sqlite3
from typing import Optional, Generator, Tuple
from contextlib import contextmanager

SCHEMA_SQL_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def _find_git_context(start_dir: str) -> Tuple[Optional[str], Optional[str]]:
    """Walk up from start_dir to locate (worktree_root, git_dir).

    Handles both regular repositories (`.git/` directory) and linked git worktrees
    (`.git` file containing `gitdir: <path>`). Pure Python, zero subprocesses.
    """
    cur = os.path.abspath(start_dir)
    while True:
        dot_git = os.path.join(cur, ".git")
        if os.path.isdir(dot_git):
            return cur, dot_git
        if os.path.isfile(dot_git):
            try:
                with open(dot_git, "r", encoding="utf-8") as fh:
                    first_line = fh.readline().strip()
                if first_line.lower().startswith("gitdir:"):
                    raw = first_line.split(":", 1)[1].strip()
                    git_dir = raw if os.path.isabs(raw) else os.path.normpath(os.path.join(cur, raw))
                    if os.path.isdir(git_dir):
                        return cur, git_dir
            except OSError:
                pass
            return cur, None
        parent = os.path.dirname(cur)
        if parent == cur:
            return None, None
        cur = parent


def _read_git_branch(git_dir: str) -> str:
    """Read current branch name (or detached short SHA) from `<git_dir>/HEAD`."""
    head_path = os.path.join(git_dir, "HEAD")
    try:
        with open(head_path, "r", encoding="utf-8") as fh:
            head = fh.readline().strip()
    except OSError:
        return "default"

    if head.startswith("ref:"):
        ref = head[4:].strip()
        if ref.startswith("refs/heads/"):
            return ref[len("refs/heads/"):]
        return ref
    if head:
        return f"detached-{head[:12]}"
    return "default"


def _sanitize_branch_name(branch: str) -> str:
    """Convert a git branch name (e.g. `feat/user-auth`) into a safe filename stem."""
    s = branch.replace("/", "__").replace("\\", "__")
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s)
    s = s.strip("._")
    return s or "default"


def _maybe_migrate_legacy_db(worktree_root: str, target_db: str) -> None:
    """Atomically migrate legacy `<worktree_root>/.sdlc/session.db` into `target_db` once.

    Only runs if `target_db` does not exist yet, `branches/` has no `.db` files yet,
    and a non-empty legacy `session.db` exists. Leaves `session.db` intact as backup.
    """
    if os.path.exists(target_db):
        return
    legacy_db = os.path.join(worktree_root, ".sdlc", "session.db")
    if not (os.path.isfile(legacy_db) and os.path.getsize(legacy_db) > 0):
        return
    branches_dir = os.path.dirname(target_db)
    if os.path.isdir(branches_dir):
        try:
            if any(f.endswith(".db") for f in os.listdir(branches_dir)):
                return
        except OSError:
            return

    os.makedirs(branches_dir, exist_ok=True)
    tmp_target = f"{target_db}.migrating"
    try:
        src = sqlite3.connect(legacy_db, timeout=5.0)
        dst = sqlite3.connect(tmp_target, timeout=5.0)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        os.replace(tmp_target, target_db)
    except Exception:
        try:
            if os.path.exists(tmp_target):
                os.remove(tmp_target)
        except OSError:
            pass


def resolve_db_path(cwd: Optional[str] = None, auto_migrate: bool = True) -> str:
    """Resolve the active SQLite DB path for the current workspace/worktree/branch."""
    env_override = os.environ.get("SDLC_DB_PATH")
    if env_override:
        return env_override

    start_dir = os.path.abspath(cwd or os.getcwd())
    worktree_root, git_dir = _find_git_context(start_dir)
    if worktree_root and git_dir:
        safe_branch = _sanitize_branch_name(_read_git_branch(git_dir))
        target = os.path.join(worktree_root, ".sdlc", "branches", f"{safe_branch}.db")
        if auto_migrate:
            _maybe_migrate_legacy_db(worktree_root, target)
        return target

    return os.path.join(start_dir, ".sdlc", "session.db")


DEFAULT_DB_PATH = resolve_db_path(auto_migrate=False)


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Create and configure a SQLite connection with Foreign Keys and Row factory."""
    if db_path is None:
        db_path = resolve_db_path()

    if db_path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)

    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    conn.execute("PRAGMA cache_size = -64000;")  # 64MB RAM page cache
    conn.execute("PRAGMA temp_store = MEMORY;")  # In-memory temporary tables & sorts

    if db_path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")  # Optimal & safe with WAL
        conn.execute("PRAGMA mmap_size = 268435456;")  # 256MB memory-mapped I/O
        conn.execute("PRAGMA wal_autocheckpoint = 1000;")  # Checkpoint every 1000 pages (~4MB)
        _ensure_v3_migrations(conn)
    return conn


def _ensure_v3_migrations(conn: sqlite3.Connection) -> None:
    """Idempotently upgrade an existing v2/v3 SQLite DB to v4 schema in-place without data loss."""
    try:
        ver = conn.execute("PRAGMA user_version;").fetchone()[0]
        if ver >= 4:
            return
        has_base = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='change_state';"
        ).fetchone()
        if not has_base:
            return
        alter_stmts = [
            "ALTER TABLE change_state ADD COLUMN model_tier TEXT NOT NULL DEFAULT 'frontier-lean';",
            "ALTER TABLE role_memory ADD COLUMN status TEXT NOT NULL DEFAULT 'ACTIVE';",
            "ALTER TABLE role_memory ADD COLUMN evidence_trace_id TEXT;",
            "ALTER TABLE task_graph ADD COLUMN proof_id TEXT;",
            "ALTER TABLE qa_bugs ADD COLUMN red_proof_id TEXT;",
            "ALTER TABLE qa_bugs ADD COLUMN green_proof_id TEXT;",
            "ALTER TABLE phase_handoff ADD COLUMN file_summaries TEXT;",
        ]
        for stmt in alter_stmts:
            try:
                conn.execute(stmt)
            except sqlite3.OperationalError:
                pass  # Column already exists
        if os.path.isfile(SCHEMA_SQL_PATH):
            with open(SCHEMA_SQL_PATH, "r", encoding="utf-8") as fh:
                conn.executescript(fh.read())
        conn.execute("PRAGMA user_version = 4;")
        conn.commit()
    except Exception:
        pass


def init_db(db_path: Optional[str] = None, schema_path: Optional[str] = None) -> sqlite3.Connection:
    """Initialize database by executing the schema.sql DDL."""
    if schema_path is None:
        schema_path = SCHEMA_SQL_PATH
    if db_path is None:
        db_path = resolve_db_path()

    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    conn = get_connection(db_path)
    conn.executescript(schema_sql)
    conn.commit()
    return conn


@contextmanager
def transaction(db_path: Optional[str] = None) -> Generator[sqlite3.Connection, None, None]:
    """Context manager for atomic database transactions."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
