"""
Antigravity Dynamic Workflow Template (`/run-workflow`) — Parallel S5 QA & Forensics Fan-Out.
Demonstrates isolated-context parallel verification across independent modules or test suites
using Antigravity's `run_workflow` runtime without polluting the coordinator context window.
"""

def run_parallel_audit(change_id: str, test_files: list[str]) -> dict:
    """Reference workflow entrypoint for `/run-workflow`."""
    import json
    import subprocess

    legality = subprocess.run(
        ["python3", ".agents/skills/qa-verify/scripts/check_test_legality.py", "--paths", *test_files],
        capture_output=True,
        text=True,
    )
    skillscan = subprocess.run(
        ["bin/sdlc-skillscan", "--quiet"],
        capture_output=True,
        text=True,
    )
    return {
        "change_id": change_id,
        "legality_exit": legality.returncode,
        "legality_report": json.loads(legality.stdout) if legality.stdout.strip().startswith("{") else legality.stdout,
        "skillscan_exit": skillscan.returncode,
    }
