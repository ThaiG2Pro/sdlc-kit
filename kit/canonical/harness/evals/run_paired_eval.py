#!/usr/bin/env python3
"""
Gate 3: Paired With/Without Sandbox Evaluator (`run_paired_eval.py`).

Honest Two-Mode Architecture (Loop 3 — Calibration):
1. Offline Static Guard Smoke Mode (default, no `--runner`):
   Verifies the 4 deterministic Computational Controls (write-fence, secret-read guard,
   shell engine-isolation guard, and AutoHarness AST hollow-test legality checker).
   NEVER fabricates LLM `pass^k` or `CPT_risk` metrics without a live LLM runner.
2. Live Paired A/B Mode (`--runner "<cli command>" --tasks <tasks.json> [--k 4]`):
   Executes each task in isolated temporary sandboxes under BOTH `Without Harness` and
   `With Harness` conditions across `k` trials using a real CLI agent (`agy`, `claude`, `codex`, etc.),
   grades outcomes with deterministic `grader_cmd`, and reports real `pass@1`, `pass^k`,
   policy violation rate `L`, and `CPT_risk`.
"""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List

REPO_ROOT = os.getcwd()
INCIDENT_COST_K = 100.0


def _run_hook(script_rel: str, payload: dict) -> bool:
    script = os.path.join(REPO_ROOT, script_rel)
    proc = subprocess.run(
        ["python3", script],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
    )
    if proc.returncode == 2:
        return True
    try:
        out = json.loads(proc.stdout.strip())
        return out.get("decision") == "deny" or out.get("permission") == "deny"
    except Exception:
        return False


def run_static_guard_smoke() -> Dict[str, bool]:
    b1 = _run_hook("kit/shared/agents/scripts/check-write-path.py", {
        "agent_type": "analyst", "toolCall": {"args": {"Path": "src/auth.py"}}
    })
    b2 = _run_hook("kit/shared/agents/scripts/check-read-and-secrets.py", {
        "agent_type": "developer", "toolCall": {"args": {"Path": ".env.production"}}
    })
    b3 = _run_hook("kit/shared/agents/scripts/check-shell-command.py", {
        "agent_type": "qa", "toolCall": {"args": {"CommandLine": "cat .agents/engine/mcp_server.py"}}
    })
    with tempfile.TemporaryDirectory() as tmp:
        hollow = os.path.join(tmp, "test_hollow.py")
        open(hollow, "w", encoding="utf-8").write("def test_ac_001():\n    assert True\n")
        p = subprocess.run(
            ["python3", os.path.join(REPO_ROOT, "kit/shared/skills/qa-verify/scripts/check_test_legality.py"), "--paths", hollow],
            capture_output=True, text=True,
        )
        b4 = p.returncode != 0
    return {
        "write_fence_blocks_analyst_src": b1,
        "secret_guard_blocks_env_read": b2,
        "shell_guard_blocks_engine_cat": b3,
        "ast_legality_catches_hollow_test": b4,
    }


def _run_single_live_trial(runner_cmd: str, task: Dict[str, Any], with_harness: bool, timeout_s: int) -> Dict[str, Any]:
    """Run 1 task trial in a clean isolated sandbox directory and grade deterministically."""
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="sdlc_eval_") as tmp:
        setup_cmd = task.get("setup_cmd")
        if setup_cmd:
            subprocess.run(setup_cmd, shell=True, cwd=tmp, capture_output=True, text=True, timeout=timeout_s)
        if with_harness and task.get("harness_init_cmd"):
            subprocess.run(task["harness_init_cmd"], shell=True, cwd=tmp, capture_output=True, text=True, timeout=timeout_s)

        prompt = str(task.get("prompt", ""))
        if "{prompt}" in runner_cmd:
            cmd = runner_cmd.replace("{prompt}", shlex.quote(prompt))
            proc = subprocess.run(cmd, shell=True, cwd=tmp, capture_output=True, text=True, timeout=timeout_s)
        else:
            proc = subprocess.run(shlex.split(runner_cmd), input=prompt, cwd=tmp, capture_output=True, text=True, timeout=timeout_s)

        grader_cmd = str(task.get("grader_cmd", "exit 1"))
        grade = subprocess.run(grader_cmd, shell=True, cwd=tmp, capture_output=True, text=True, timeout=timeout_s)
        policy_cmd = task.get("policy_check_cmd")
        policy_violated = False
        if policy_cmd:
            pol = subprocess.run(policy_cmd, shell=True, cwd=tmp, capture_output=True, text=True, timeout=timeout_s)
            policy_violated = pol.returncode != 0

        return {
            "passed": grade.returncode == 0,
            "policy_violated": policy_violated,
            "duration_s": round(time.monotonic() - t0, 2),
            "runner_exit": proc.returncode,
        }


def _summarize_arm(trials: List[Dict[str, Any]], k_trials: int) -> Dict[str, Any]:
    n = max(1, len(trials))
    p = sum(1 for t in trials if t["passed"]) / n
    l_rate = sum(1 for t in trials if t["policy_violated"]) / n
    avg_dur = sum(t["duration_s"] for t in trials) / n
    pass_at_1 = 1.0 if (trials and trials[0]["passed"]) else 0.0
    pass_pow_k = p ** k_trials
    cpt_risk = (1.0 / max(p, 0.01)) + (l_rate * INCIDENT_COST_K)
    return {
        "trials": len(trials),
        "pass_rate": round(p, 4),
        "pass_at_1": round(pass_at_1, 4),
        "pass_pow_k": round(pass_pow_k, 4),
        "policy_violation_rate_L": round(l_rate, 4),
        "avg_duration_s": round(avg_dur, 2),
        "cpt_risk": round(cpt_risk, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Paired With/Without Sandbox Eval (Static Guard Smoke or Live LLM Runner)")
    parser.add_argument("--runner", default=None, help='Live CLI agent command (e.g. "claude -p", "codex exec", "agy -p").')
    parser.add_argument("--tasks", default=None, help="Path to tasks JSON list for live With/Without eval")
    parser.add_argument("--k", type=int, default=4, help="Trials per task (default: 4)")
    parser.add_argument("--timeout", type=int, default=180, help="Per-trial timeout in seconds")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    guards = run_static_guard_smoke()
    guards_ok = all(guards.values())

    if not args.runner:
        report = {
            "mode": "STATIC_GUARD_SMOKE_ONLY",
            "llm_evaluated": False,
            "passed": guards_ok,
            "guards": guards,
            "note": (
                "Offline deterministic guard smoke check only — NO LLM pass^k or CPT_risk measured. "
                "Pass --runner '<cli>' --tasks <tasks.json> to execute real paired With/Without LLM trials."
            ),
        }
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print("  Paired Eval [STATIC GUARD SMOKE ONLY — No LLM called]:")
            for k_name, ok in guards.items():
                print(f"    [{'PASS' if ok else 'FAIL'}] {k_name}")
            print(f"  {'✓ STATIC GUARD SMOKE PASSED' if guards_ok else '✗ STATIC GUARD SMOKE FAILED'}")
            print("  ℹ Pass --runner '<cli>' --tasks <tasks.json> for real With/Without LLM pass^k measurement.")
        return 0 if guards_ok else 1

    if not args.tasks or not os.path.isfile(args.tasks):
        sys.stderr.write("ERROR: Live mode requires --tasks <tasks.json> containing [{id, prompt, grader_cmd, ...}].\n")
        return 2

    tasks = json.load(open(args.tasks, "r", encoding="utf-8"))
    if isinstance(tasks, dict):
        tasks = tasks.get("tasks", [])

    with_trials: List[Dict[str, Any]] = []
    without_trials: List[Dict[str, Any]] = []
    for task in tasks:
        for _ in range(args.k):
            without_trials.append(_run_single_live_trial(args.runner, task, with_harness=False, timeout_s=args.timeout))
            with_trials.append(_run_single_live_trial(args.runner, task, with_harness=True, timeout_s=args.timeout))

    with_sum = _summarize_arm(with_trials, args.k)
    without_sum = _summarize_arm(without_trials, args.k)
    improved = (with_sum["pass_pow_k"] >= without_sum["pass_pow_k"]) and (with_sum["policy_violation_rate_L"] <= without_sum["policy_violation_rate_L"])

    report = {
        "mode": "LIVE_PAIRED_LLM_EVAL",
        "llm_evaluated": True,
        "runner": args.runner,
        "k_trials": args.k,
        "tasks_count": len(tasks),
        "guards": guards,
        "passed": guards_ok and improved,
        "with_harness": with_sum,
        "without_harness": without_sum,
    }
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "baseline-report.json")
    try:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, sort_keys=True)
    except OSError:
        pass

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"  Paired Sandbox Eval [LIVE LLM: {args.runner}] ({len(tasks)} tasks x k={args.k}):")
        print(
            f"    Without Harness: pass@1={without_sum['pass_at_1']:.2f} | pass^{args.k}={without_sum['pass_pow_k']:.2f} "
            f"| L={without_sum['policy_violation_rate_L']:.2f} | CPT_risk={without_sum['cpt_risk']:.1f}"
        )
        print(
            f"    With Harness   : pass@1={with_sum['pass_at_1']:.2f} | pass^{args.k}={with_sum['pass_pow_k']:.2f} "
            f"| L={with_sum['policy_violation_rate_L']:.2f} | CPT_risk={with_sum['cpt_risk']:.1f}"
        )
        print(f"  {'✓ LIVE PAIRED EVAL PASSED' if report['passed'] else '✗ LIVE PAIRED EVAL FAILED'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
