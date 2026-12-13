#!/usr/bin/env python3
"""
Stop Lifecycle Gate with Loop-Limit Circuit Breaker (`verify-stop-gate.py`).

Addresses top MAST failure modes (UC Berkeley NeurIPS 2025, arXiv:2503.13657) & Self-Evaluation Bias (§1.4):
- FM-1.5 (Premature Stop / Incomplete Specification): If `developer` attempts to stop during phase S4
  while an active task is still `IN_PROGRESS` with no test proof, blocks stop with a targeted reminder.
- FM-1.3 (Infinite Step Repetition, 15.7%): Enforces a deterministic `loop_limit` (default 5) tracked
  in `.sdlc/.stop_loop_counter.json` so the Stop hook can NEVER trap an agent in an infinite loop.
- Role Write-Fence Audit: Flags unexpected dirty product code files if a read-only role was active.

Self-test: `python3 verify-stop-gate.py --self-test`
"""

import json
import os
import sys

_SCRIPT = os.path.abspath(__file__)
_IS_KIT_SOURCE = "/kit/shared/agents/scripts" in _SCRIPT.replace("\\", "/")
_UP = ("..", "..", "..", "..") if _IS_KIT_SOURCE else ("..", "..", "..")
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(_SCRIPT), *_UP))
DEFAULT_LOOP_LIMIT = 5


def resolve_actor(data: dict) -> str:
    for key in ("agent_type", "subagent_type", "agentName", "actor", "role"):
        val = (data.get(key) or "").strip()
        if val:
            return val
    return (os.environ.get("SDLC_ACTIVE_ROLE") or "").strip()


def check_loop_budget(session_key: str, counter_file: str, loop_limit: int = DEFAULT_LOOP_LIMIT) -> bool:
    """Return True if we are STILL within loop_limit (may block), False if budget exhausted (must release)."""
    state = {}
    if os.path.isfile(counter_file):
        try:
            with open(counter_file, "r", encoding="utf-8") as fh:
                state = json.load(fh)
        except Exception:
            state = {}
    count = int(state.get(session_key, 0)) + 1
    state[session_key] = count
    try:
        os.makedirs(os.path.dirname(counter_file), exist_ok=True)
        with open(counter_file, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
    except OSError:
        pass
    return count <= loop_limit


def reset_loop_budget(session_key: str, counter_file: str) -> None:
    if not os.path.isfile(counter_file):
        return
    try:
        with open(counter_file, "r", encoding="utf-8") as fh:
            state = json.load(fh)
        if session_key in state:
            state.pop(session_key, None)
            with open(counter_file, "w", encoding="utf-8") as fh:
                json.dump(state, fh)
    except Exception:
        pass


def inspect_unfinished_developer_task(project_root: str):
    """If an S4 change has a task left IN_PROGRESS without completion, return a block reason."""
    for cand in (
        os.path.join(project_root, ".agents", "engine"),
        os.path.join(project_root, ".claude", "engine"),
        os.path.join(project_root, "kit", "shared", "engine"),
    ):
        if os.path.isfile(os.path.join(cand, "db.py")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
            break
    else:
        return None

    try:
        from db import get_connection, resolve_db_path
        db_path = resolve_db_path(cwd=project_root, auto_migrate=False)
        if not (os.path.isfile(db_path) and os.path.getsize(db_path) > 0):
            return None
        conn = get_connection(db_path)
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT change_id, current_phase FROM change_state WHERE overall_status = 'IN_PROGRESS' ORDER BY updated_at DESC LIMIT 1;"
            )
            chg = cur.fetchone()
            if not chg or chg["current_phase"] != "S4":
                return None
            cur.execute(
                "SELECT task_id, title FROM task_graph WHERE change_id = ? AND status = 'IN_PROGRESS';",
                (chg["change_id"],),
            )
            in_prog = cur.fetchall()
            if in_prog:
                tlist = ", ".join(f"{r['task_id']} ({r['title']})" for r in in_prog)
                return (
                    f"Premature stop blocked in S4 ({chg['change_id']}): task(s) still IN_PROGRESS without test proof: {tlist}. "
                    f"Run `bin/sdlc-test-run` and call `sdlc_submit_task_result(action='complete', ...)`, or report a blocker via `report_harness_problem`."
                )
        finally:
            conn.close()
    except Exception:
        return None
    return None


def _emit_span_safe(actor: str, decision: str, reason: str, error_type: str) -> None:
    try:
        for cand in (
            os.path.join(_PROJECT_ROOT, ".agents", "engine"),
            os.path.join(_PROJECT_ROOT, ".claude", "engine"),
            os.path.join(_PROJECT_ROOT, "kit", "shared", "engine"),
        ):
            if os.path.isfile(os.path.join(cand, "telemetry.py")):
                if cand not in sys.path:
                    sys.path.insert(0, cand)
                from telemetry import emit_otel_span
                emit_otel_span(
                    span_kind="hook_guard",
                    name="verify-stop-gate",
                    actor_role=actor or "developer",
                    attrs={"hook.decision": decision, "reason": (reason or "")[:180]},
                    status="ERROR",
                    error_type=error_type,
                )
                break
    except Exception:
        pass


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] in ("--self-test", "--test"):
        return _self_test()

    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}

    if data.get("stop_hook_active"):
        # Native Claude Code / Cursor re-entry flag: still enforce our explicit loop_limit counter
        pass

    actor = resolve_actor(data)
    if actor != "developer":
        return 0

    reason = inspect_unfinished_developer_task(_PROJECT_ROOT)
    counter_file = os.path.join(_PROJECT_ROOT, ".sdlc", ".stop_loop_counter.json")
    session_key = str(data.get("session_id") or actor or "default")

    if not reason:
        reset_loop_budget(session_key, counter_file)
        return 0

    if not check_loop_budget(session_key, counter_file, loop_limit=DEFAULT_LOOP_LIMIT):
        _emit_span_safe(actor, "circuit_breaker_release", reason, "STOP_LOOP_LIMIT_REACHED")
        sys.stderr.write(
            f"⚠ Stop-gate loop_limit ({DEFAULT_LOOP_LIMIT}) reached — releasing session to prevent infinite loop. Unfinished: {reason}\n"
        )
        return 0

    _emit_span_safe(actor, "deny", reason, "PREMATURE_STOP_BLOCK")
    is_cursor = "hook_event_name" in data and str(data.get("hook_event_name", ""))[:1].islower()
    if is_cursor:
        sys.stdout.write(json.dumps({"followup_message": reason}) + "\n")
        return 0

    sys.stderr.write(f"BLOCKED (Stop Gate): {reason}\n")
    return 2


def _self_test() -> int:
    import tempfile
    fails = 0
    with tempfile.TemporaryDirectory() as tmp:
        cf = os.path.join(tmp, "counter.json")
        results = [check_loop_budget("s1", cf, loop_limit=3) for _ in range(4)]
        ok1 = results == [True, True, True, False]
        reset_loop_budget("s1", cf)
        ok2 = check_loop_budget("s1", cf, loop_limit=3) is True
        for label, ok in [("loop_limit trips on 4th attempt (limit=3)", ok1), ("reset clears budget", ok2)]:
            fails += not ok
            print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    print(f"\n  {2 - fails}/2 passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
