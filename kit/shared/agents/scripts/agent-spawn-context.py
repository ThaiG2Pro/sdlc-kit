#!/usr/bin/env python3
"""
SQLite Context Engine SessionStart / agentSpawn Hook (`agent-spawn-context.py`).

Replaces legacy v1 Markdown baton (`_state.json`, `_handoff.md`) entirely (Locked Decision D2).
Queries the active branch/worktree SQLite DB in <2ms and outputs a compact (<15 lines)
orientation block ONLY when an active IN_PROGRESS/BLOCKED change exists (keeping idle plain
sessions 100% silent to preserve KV-Cache and attention budget).
"""

import os
import re
import sys
from datetime import date

_SCRIPT = os.path.abspath(__file__)
_IS_KIT_SOURCE = "/kit/shared/agents/scripts" in _SCRIPT.replace("\\", "/")
_UP = ("..", "..", "..", "..") if _IS_KIT_SOURCE else ("..", "..", "..")
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(_SCRIPT), *_UP))

try:
    os.chdir(_PROJECT_ROOT)
except OSError:
    pass


def _find_engine_dir() -> str:
    for cand in (
        os.path.join(_PROJECT_ROOT, ".agents", "engine"),
        os.path.join(_PROJECT_ROOT, ".claude", "engine"),
        os.path.join(_PROJECT_ROOT, ".codex", "engine"),
        os.path.join(_PROJECT_ROOT, ".cursor", "engine"),
        os.path.join(_PROJECT_ROOT, ".kiro", "engine"),
        os.path.join(_PROJECT_ROOT, "kit", "shared", "engine"),
    ):
        if os.path.isfile(os.path.join(cand, "db.py")):
            return cand
    return ""


def _check_unhobble_schedule() -> None:
    manifest_path = os.path.join(_PROJECT_ROOT, ".harness", "manifest.yaml")
    if not os.path.isfile(manifest_path):
        return
    try:
        with open(manifest_path, "r", encoding="utf-8") as fh:
            txt = fh.read()
        m = re.search(r"^next_scheduled_audit:\s*[\"']?(\d{4}-\d{2}-\d{2})[\"']?", txt, flags=re.MULTILINE)
        if m and date.today().isoformat() > m.group(1):
            print(f"⚠ Unhobbling audit overdue (due {m.group(1)}) — run `bin/sdlc-unhobble --check` to prune stale scaffolding.")
    except Exception:
        pass


def main() -> int:
    _check_unhobble_schedule()
    engine_dir = _find_engine_dir()
    if not engine_dir:
        return 0
    if engine_dir not in sys.path:
        sys.path.insert(0, engine_dir)

    try:
        from db import get_connection, resolve_db_path
        from services import SDLCServices
        from state_machine import SDLCStateMachine
    except Exception:
        return 0

    db_path = resolve_db_path(cwd=_PROJECT_ROOT, auto_migrate=False)
    if not (os.path.isfile(db_path) and os.path.getsize(db_path) > 0):
        return 0

    role = (
        sys.argv[1].strip()
        if len(sys.argv) > 1 and not sys.argv[1].startswith("-")
        else os.environ.get("SDLC_ACTIVE_ROLE", "developer")
    )

    try:
        conn = get_connection(db_path)
        try:
            sm = SDLCStateMachine(conn)
            srv = SDLCServices(conn)
            report = sm.change_status_report()
            if report.get("status") == "NO_CHANGES":
                return 0
            chg = report["change"]
            if chg.get("overall_status") == "ARCHIVED":
                return 0

            cid = chg["change_id"]
            tasks = report["tasks"]
            done_cnt = tasks["by_status"].get("COMPLETED", 0)
            bugs_open = report["bugs"]["open"]
            blk_cnt = len(report["blockers"])

            print(
                f"[SDLC Context Engine] Active: {cid} | type={chg['work_type']} | "
                f"phase={chg['current_phase']} | scope={chg['scope']} | tier={chg.get('model_tier', 'frontier-lean')}"
            )
            print(
                f"  Progress: tasks={done_cnt}/{tasks['total']} completed | "
                f"reqs={report['requirements']['total']} | open_bugs={bugs_open} | blockers={blk_cnt}"
            )
            ho = srv.handoff_get_latest(cid)
            if ho and ho.get("reading_order"):
                ro = ", ".join(str(x) for x in ho["reading_order"][:8])
                print(f"  Handoff Reading Order ({ho.get('from_phase', '?')}->{ho.get('to_phase', '?')}): {ro}")
            if role in ("analyst", "architect", "developer", "qa", "intake", "onboarder", "context-refresh"):
                digest = srv.memory_get_injected_digest(role, limit=3)
                if digest:
                    print(f"  Memory Digest ({role}): " + " || ".join(digest))
        finally:
            conn.close()
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
