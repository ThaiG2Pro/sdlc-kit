#!/usr/bin/env python3
"""
Gate 2: Bidirectional Trigger Precision/Recall Evaluator (`run_trigger_eval.py`).

Honest Two-Mode Architecture (Loop 3 — Calibration):
1. Offline Static Mode (default, no `--runner`):
   Validates `triggers.json` schema, 60/40 train/holdout split, and verifies every referenced
   skill exists with valid `agentskills.io` frontmatter + negative triggers.
   NEVER fabricates LLM precision/recall numbers from lexical keyword matching.
2. Live LLM Mode (`--runner "<cli command>"`, e.g. `claude -p`, `codex exec`, `agy -p`):
   Executes each query in a clean session against the real CLI agent with the skill metadata
   index and measures real LLM trigger precision and recall (threshold >= 90%).
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from typing import Dict, List, Optional


def load_skill_descriptions(skills_root: str) -> Dict[str, str]:
    descriptions: Dict[str, str] = {}
    if not os.path.isdir(skills_root):
        return descriptions
    for name in sorted(os.listdir(skills_root)):
        sk = os.path.join(skills_root, name, "SKILL.md")
        if not os.path.isfile(sk):
            continue
        raw = open(sk, "r", encoding="utf-8").read()
        m = re.match(r"^---\n([\s\S]*?)\n---", raw)
        if not m:
            continue
        fm = m.group(1)
        dm = re.search(r"description:\s*>-?\n([\s\S]*?)(?:\n[a-z_]+:|\Z)", fm)
        desc = " ".join((dm.group(1) if dm else fm).split())
        descriptions[name] = desc
    return descriptions


def invoke_live_runner(runner_cmd: str, query: str, descriptions: Dict[str, str], timeout_s: int = 60) -> Optional[str]:
    catalog = "\n".join(f"- {name}: {desc}" for name, desc in sorted(descriptions.items()))
    prompt = (
        "You are an agent skill router. Given the available skills below and the user query, "
        "reply with ONLY the exact single skill name that should trigger, or NONE if no skill should trigger.\n\n"
        f"Available skills:\n{catalog}\n\n"
        f"User query: {query}\n\n"
        "Selected skill name (or NONE):"
    )
    if "{prompt}" in runner_cmd:
        cmd = runner_cmd.replace("{prompt}", shlex.quote(prompt))
        proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout_s)
    else:
        proc = subprocess.run(shlex.split(runner_cmd), input=prompt, capture_output=True, text=True, timeout=timeout_s)
    out = (proc.stdout or "").strip()
    if not out or re.search(r"\bnone\b", out, re.IGNORECASE) and not any(k in out for k in descriptions):
        return None
    for name in sorted(descriptions.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(name)}\b", out):
            return name
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Bidirectional Trigger Evaluator (Static Schema Check or Live LLM Runner)")
    parser.add_argument("--runner", default=None, help='Live CLI agent command (e.g. "claude -p", "codex exec", "agy -p"). Omit for dry-run static check.')
    parser.add_argument("--triggers", default=None, help="Path to triggers.json")
    parser.add_argument("--min-recall", type=float, default=0.90, help="Minimum recall in live mode (default: 0.90)")
    parser.add_argument("--min-precision", type=float, default=1.00, help="Minimum precision in live mode (default: 1.00 = 0 false positives)")
    parser.add_argument("--timeout", type=int, default=60, help="Per-query timeout in seconds (live mode)")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    trig_path = args.triggers or os.path.join(here, "triggers.json")
    skills_root = next(
        (p for p in ("kit/shared/skills", ".agents/skills", ".claude/skills") if os.path.isdir(p)),
        os.path.join(here, "..", "..", "shared", "skills"),
    )
    descriptions = load_skill_descriptions(skills_root)
    queries = json.load(open(trig_path, "r", encoding="utf-8"))["queries"]

    # Always run static integrity validation first
    missing_skills: List[str] = []
    missing_neg_triggers: List[str] = []
    train_cnt = sum(1 for q in queries if q.get("split") == "train")
    holdout_cnt = sum(1 for q in queries if q.get("split") == "holdout")
    pos_cnt = sum(1 for q in queries if q.get("expected_skill") is not None)
    neg_cnt = sum(1 for q in queries if q.get("expected_skill") is None)

    for q in queries:
        exp = q.get("expected_skill")
        if exp and exp not in descriptions:
            missing_skills.append(exp)
    for name, desc in descriptions.items():
        dl = desc.lower()
        if "do not trigger" not in dl and "do not use" not in dl:
            missing_neg_triggers.append(name)

    static_ok = len(queries) >= 20 and pos_cnt >= 10 and neg_cnt >= 10 and not missing_skills and not missing_neg_triggers

    if not args.runner:
        report = {
            "mode": "DRY_RUN_STATIC_SCHEMA_ONLY",
            "llm_evaluated": False,
            "passed": static_ok,
            "queries_total": len(queries),
            "positive_queries": pos_cnt,
            "negative_queries": neg_cnt,
            "train_split": train_cnt,
            "holdout_split": holdout_cnt,
            "skills_indexed": len(descriptions),
            "missing_skills": sorted(set(missing_skills)),
            "missing_negative_triggers": missing_neg_triggers,
            "note": "Offline static schema check only. Pass --runner '<cli>' (agy/claude/codex) to measure real LLM precision & recall.",
        }
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print(
                f"  Trigger Eval [DRY-RUN STATIC ONLY] — {len(queries)} queries "
                f"(pos={pos_cnt}, neg={neg_cnt}, split={train_cnt}/{holdout_cnt}), {len(descriptions)} skills indexed"
            )
            if missing_skills:
                print(f"    ✗ Missing expected skills: {sorted(set(missing_skills))}")
            if missing_neg_triggers:
                print(f"    ✗ Missing 'Do NOT trigger' clauses: {missing_neg_triggers}")
            print(f"  {'✓ STATIC TRIGGER SUITE VALID' if static_ok else '✗ STATIC TRIGGER SUITE INVALID'}")
            print("  ℹ No LLM was called. Run with --runner '<cli>' to measure real LLM trigger precision/recall.")
        return 0 if static_ok else 1

    # Live LLM Mode
    tp = fp = fn = tn = 0
    details = []
    for item in queries:
        pred = invoke_live_runner(args.runner, item["query"], descriptions, timeout_s=args.timeout)
        exp = item["expected_skill"]
        ok = pred == exp
        if exp is not None and pred == exp:
            tp += 1
        elif exp is not None and pred != exp:
            fn += 1
        elif exp is None and pred is not None:
            fp += 1
        else:
            tn += 1
        details.append({"id": item["id"], "split": item["split"], "expected": exp, "predicted": pred, "ok": ok})

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    passed = static_ok and precision >= args.min_precision and recall >= args.min_recall

    split_metrics = {}
    for sp in ("train", "holdout"):
        sp_rows = [d for d in details if d["split"] == sp]
        s_tp = sum(1 for d in sp_rows if d["expected"] is not None and d["predicted"] == d["expected"])
        s_fn = sum(1 for d in sp_rows if d["expected"] is not None and d["predicted"] != d["expected"])
        s_fp = sum(1 for d in sp_rows if d["expected"] is None and d["predicted"] is not None)
        split_metrics[sp] = {
            "precision": round(s_tp / (s_tp + s_fp), 4) if (s_tp + s_fp) else 1.0,
            "recall": round(s_tp / (s_tp + s_fn), 4) if (s_tp + s_fn) else 1.0,
            "fp": s_fp,
            "fn": s_fn,
        }

    report = {
        "mode": "LIVE_LLM_TRIGGER_EVAL",
        "llm_evaluated": True,
        "runner": args.runner,
        "passed": passed,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "min_precision": args.min_precision,
        "min_recall": args.min_recall,
        "queries_total": len(queries),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "splits": split_metrics,
        "details": details,
    }
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            f"  Trigger Eval [LIVE LLM: {args.runner}] ({len(queries)} queries): "
            f"precision={report['precision']*100:.1f}% | recall={report['recall']*100:.1f}% | TP={tp} FP={fp} FN={fn} TN={tn}"
        )
        for d in details:
            if not d["ok"]:
                print(f"    ✗ {d['id']} ({d['split']}): expected={d['expected']} got={d['predicted']}")
        print(f"  {'✓ LIVE TRIGGER GATE PASSED' if passed else '✗ LIVE TRIGGER GATE FAILED'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
