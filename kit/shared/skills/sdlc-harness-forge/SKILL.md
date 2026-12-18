---
name: sdlc-harness-forge
description: >-
  Compiles an empirically verified Agent Harness Workflow or Stack Preset
  (Root Map, SKILL.md, deterministic scripts, hooks, sandbox, and paired evals)
  for a target domain or tech stack. Use when designing a new domain workflow,
  creating a stack preset (Go, Rust, FinTech), or upgrading an ad-hoc skill.
  Do NOT trigger for one-off code edits, S1-S6 feature delivery, or quick Q&A.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  methodology: "cta+tdd-red-green+skillalign+skillalchemy+controls-matrix+meta-harness+unhobbling"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# SDLC Harness Forge — 6-Phase Scientific Harness Compiler

## 1. Opening Contract & Hard Invariants (Primacy Zone)
- **Deliverable**: Canonical IR package (`kit/` + `.harness/`) compiled to target adapters (`agy`, `claude`, `codex`, `cursor`, `kiro`) with passing static, trigger, security, and paired With/Without evals.
- **Hard Stop Conditions**:
  - **RED Baseline Gate**: Run baseline WITHOUT skill first (`k >= 3`). If baseline already achieves `pass^3 >= 90%`, **STOP** — do not create a skill (prevents negative transfer and `+20%` token overhead).
  - Never author a `SKILL.md` from parametric memory before completing Phase 0–2 evidence & CTA elicitation.
- **Immutable Laws**:
  - Push all deterministic security, secret, syntax, and done-gate invariants into Hooks/Scripts (`exit 2` / JSON `deny`) — never leave them solely in Markdown prose.
  - Tag every scaffolding component with `target_model_baseline` and `ablatable` in `.harness/manifest.yaml`.

## 2. 6-Phase Scientific Pipeline
1. **Phase 0/1 — CTA Elicitation & SkillAlign Profile (`references/profiling-rubric.md`)**:
   - Collect `>=2–3` real expert artifacts (approved PRs, recurring review comments, incident logs) and run structured **Cognitive Task Analysis (CTA)** to extract 4 tacit layers: **Critical Cues**, **Expert Strategies**, **Fatal Pitfalls**, and **Taste/Quality Bar**.
   - Score 6 SkillAlign capability gaps, assign Degrees of Freedom per step, match `model_tier` (`frontier-lean` default), and start at Tier 1 (single-agent + `<=3` skills) unless measured ceilings demand escalation.
2. **Phase 2 — Baseline RED, Forensics & Admission (`references/admission-gate.md`)**:
   - Build a Dev / Held-out `tasks.json` with deterministic `grader_cmd` (plus **Binary Rubric LLM-as-a-Judge** calibrated via **Critique Shadowing** `Cohen's κ >= 0.70` on 30–50 samples for subjective criteria; cross-family judge + position swap).
   - Run Without-Skill Baseline RED (`k >= 3–5`) and save Raw Execution Traces. Run `bin/sdlc-forensics` and filter every candidate rule through the 3-Bucket Admission Gate (`GENERAL_RULE` / `SCOPED_REFERENCE` / `EXCLUDED`).
3. **Phase 3 — Backpressure First, Then U-Curve Skills (`references/controls-matrix.md`)**:
   - Author non-interactive `scripts/` (`--help`, `--dry-run`, actionable errors) and `failClosed` hooks **first** to eliminate deterministic failure classes.
   - Author `<=3` focused `SKILL.md` files (`100–400` lines, `<5,000` tokens, `<512` char CSO `description` with Negative Triggers, U-curve Primacy Invariants + `DON'T/DO` examples + Rationalization Table + Recency Falsifiable DoD).
4. **Phase 4 — Compile Multi-Target IR (`bin/init.mjs`)**: Write Canonical IR under `kit/` / `.harness/` and compile target adapters without duplicating `AGENTS.md` prose across rule files.
5. **Phase 5 — Fresh-Agent GREEN Eval, Pressure Test & Audit**:
   - Run `.harness/evals/validate_skills_ref.py`, `.harness/evals/run_trigger_eval.py` (20+ queries with indirect positives & near-miss negatives; recall `>=90%`, 0% false positives), `bin/sdlc-skillscan`, and `.harness/evals/run_paired_eval.py --runner "<cli>" --tasks <tasks.json>` on **fresh isolated agents** (measure `avg@k`, `pass@1`, `pass^k`, `variance`, `L`, `CPT_risk`).
   - Run **Independent Auditor** on raw traces + **Pressure Scenarios** (3+ simultaneous pressures) on discipline skills; refine via max 2–3 **Delta patches** with **Preserve Ledger** verified on Held-out.
6. **Phase 6 — Instrument Evolution & Unhobbling**: Verify OTel tracing (`.sdlc/traces/`), move passing evals to Regression Suite, and run `bin/sdlc-unhobble --triage` / `--ablate` on every major model upgrade or 90-day cycle.

## 3. Rationalization Counters & Red Flags
| Excuse You Might Think | Reality |
|---|---|
| "I know this domain well; I can write `SKILL.md` in one shot without Baseline RED." | One-shot self-generated skills drop performance by -1.3 pp on average (SkillsBench). Prove failures on raw traces first. |
| "Static schema validation passed, so the skill is ready to ship." | Syntax checks never catch undertriggering, reward hacking, or negative transfer. Run fresh-agent paired evals. |
| "Let's add 6 skills so every edge case is covered." | Active skills >3 suffer diminishing returns and IFScale omission. Keep `<=3` focused skills and push details to `references/` (depth 1). |

**Red Flags (Stop Immediately)**: Writing skills when baseline `pass^3 >= 90%`, testing skills inside the authoring session (context leak), or duplicating `AGENTS.md` rules into `.mdc`/`.agents/rules/`.

## 4. Falsifiable Definition of Done (Recency Zone)
Do not declare a harness package ready until ALL four observable checks pass:
1. `python3 .harness/evals/validate_skills_ref.py` and `bin/sdlc-skillscan` both exit with code `0`.
2. `python3 .harness/evals/run_trigger_eval.py` validates 20+ queries (with true near-miss negatives); live mode achieves recall `>=90%` and `0%` false positives.
3. `python3 .harness/evals/run_paired_eval.py` passes Static Guard Smoke (`exit 0`) and live With/Without trials show improved `pass^k` with `L == 0` on both Dev and Held-out splits.
4. Every scaffolding component is registered in `.harness/manifest.yaml` with `ablatable` metadata and `bin/sdlc-doctor` exits `0`.
