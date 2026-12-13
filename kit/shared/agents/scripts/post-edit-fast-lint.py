#!/usr/bin/env python3
"""
PostToolUse / afterFileEdit Fast Syntax & Lint Sensor (`post-edit-fast-lint.py`).

Implements SWE-agent ACI immediate edit-time syntax feedback (§3.2 & §3.3, +3 pts accuracy):
- Validates `.py` (`py_compile`), `.json` (`json.load`), and `.js`/`.mjs` (`node --check`) in <1.5s.
- Emits ZERO output when syntax is clean (0 context tokens consumed on clean edits).
- Emits concise line-numbered syntax diagnostics + actionable fix hint when broken.
Self-test: `python3 post-edit-fast-lint.py --self-test`
"""

import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile


def extract_edited_path(data: dict) -> str:
    ti = data.get("tool_input") or data.get("toolInput") or {}
    tc_args = (data.get("toolCall") or {}).get("args") or {}
    return (
        ti.get("file_path")
        or ti.get("path")
        or tc_args.get("Path")
        or data.get("file_path")
        or data.get("path")
        or ""
    )


def check_syntax(file_path: str):
    """Return error string if `file_path` has a syntax error, else None."""
    if not file_path or not os.path.isfile(file_path):
        return None
    ext = os.path.splitext(file_path)[1].lower()

    if ext == ".py":
        try:
            py_compile.compile(file_path, doraise=True)
            return None
        except py_compile.PyCompileError as exc:
            return f"[Fast-Lint Syntax Error in {file_path}] {exc.msg}\n  Fix: Repair the Python syntax error before moving to the next file."

    if ext == ".json":
        try:
            with open(file_path, "r", encoding="utf-8") as fh:
                json.load(fh)
            return None
        except Exception as exc:
            return f"[Fast-Lint JSON Error in {file_path}] {exc}\n  Fix: Ensure valid JSON syntax (check trailing commas and quotes)."

    if ext in (".js", ".mjs", ".cjs") and shutil.which("node"):
        proc = subprocess.run(["node", "--check", file_path], capture_output=True, text=True, timeout=3)
        if proc.returncode != 0:
            err_lines = "\n".join((proc.stderr or "").strip().splitlines()[:6])
            return f"[Fast-Lint JS Syntax Error in {file_path}]\n{err_lines}\n  Fix: Correct the JavaScript syntax error immediately."

    return None


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] in ("--self-test", "--test"):
        return _self_test()

    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0  # Post-hook is a feedback sensor, never crash on empty post-hook payload

    path = extract_edited_path(data)
    err = check_syntax(path)
    if err:
        sys.stderr.write(err + "\n")
    return 0


def _self_test() -> int:
    fails = 0
    with tempfile.TemporaryDirectory() as tmp:
        good_py = os.path.join(tmp, "ok.py")
        bad_py = os.path.join(tmp, "bad.py")
        bad_json = os.path.join(tmp, "bad.json")
        open(good_py, "w", encoding="utf-8").write("def add(a, b):\n    return a + b\n")
        open(bad_py, "w", encoding="utf-8").write("def add(a, b)\n    return a + b\n")
        open(bad_json, "w", encoding="utf-8").write('{"a": 1,}')

        cases = [
            ("valid python", check_syntax(good_py) is None),
            ("broken python caught", check_syntax(bad_py) is not None),
            ("broken json caught", check_syntax(bad_json) is not None),
        ]
        for label, ok in cases:
            fails += not ok
            print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    print(f"\n  {3 - fails}/3 passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
