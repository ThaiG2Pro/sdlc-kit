---
name: sdlc-harness-forge
description: >-
  Compiles a complete, empirically verified Agent Harness Workflow or Stack Preset
  package (Root Map, modular SKILL.md, deterministic scripts, lifecycle hooks, sandbox
  policy, and paired eval suite) for a specific domain or tech stack using a 6-phase
  scientific pipeline (SkillAlign + SkillAlchemy + Controls Matrix + Multi-Target IR +
  Paired Eval + Unhobbling). Use when designing a new domain workflow, creating a new
  stack preset (Go, Rust, FinTech, Healthcare), or upgrading an ad-hoc skill. Do NOT
  trigger for one-off code edits, normal S1-S6 feature delivery, or quick Q&A.
license: Apache-2.0
compatibility: Requires git, shell, and Python 3.10+ for forensics, SkillScan, and eval verification.
metadata:
  schema_version: "3.0"
  methodology: "skillalign+skillalchemy+controls-matrix+probe-and-refine+unhobbling"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# SDLC Harness Forge — 6-Phase Scientific Harness Compiler

## Hard Invariants
- Never author a `SKILL.md` from parametric memory before completing Phase 2 evidence mining and admission (`bin/sdlc-forensics`).
- Never leave non-negotiable security, secret protection, formatting, or done-gates solely in Markdown prose; compile them into Hooks, Scripts, and Sandbox policies.
- Never declare a harness package ready without passing Phase 5 (`validate_skills_ref.py`, 20-query trigger split, paired `With/Without` eval, and `bin/sdlc-skillscan`).
- Tag every scaffolding component with `target_model_baseline` and `ablatable` in `.harness/manifest.yaml` for future Unhobbling audits.

## 6-Phase Execution Protocol
1. **Phase 1 — Profile (`references/profiling-rubric.md`)**: Score 6 SkillAlign capability gaps (Goal, State, Planning, Execution, Verification, Adaptation), assign Degrees of Freedom per step, match `model_tier` (`frontier-lean` default vs `mid-tier-structured`), and choose the simplest Anthropic workflow topology.
2. **Phase 2 — Mine & Admit (`references/admission-gate.md`)**: Run `bin/sdlc-forensics` in an isolated read-only subagent (live command probing + git fix hotspots + workspace-only transcripts `>=2` time slices) and lockfile-pinned domain research. Filter every rule through the 3-Bucket Admission Gate (`GENERAL_RULE` / `SCOPED_REFERENCE` / `EXCLUDED`) and record provenance via `bin/sdlc-ctx admission record`.
3. **Phase 3 — Allocate Controls (`references/controls-matrix.md`)**: Map admitted items to Root Map (`AGENTS.md` <=100 lines, include Xu & Wu code-over-stale-docs sentence), `<=3` focused Skills (`<500` lines, `<5,000` tokens, Negative Triggers, `## Gotchas`), deterministic `scripts/` (`--help`, `--dry-run`, actionable errors), minimal hooks (`failClosed: true`, `loop_limit`), and sandbox policy.
4. **Phase 4 — Compile Targets (`bin/init.mjs`)**: Write Canonical IR under `kit/` / `.harness/` and compile target adapters (`agy`, `claude`, `codex`, `cursor`, `kiro`) without duplicating prose.
5. **Phase 5 — Verify & Gate**: Run `.harness/evals/validate_skills_ref.py`, 20-query trigger precision/recall (`60/40`), paired `With/Without` trials (`k >= 3-4`, reporting `pass@1`, `pass^k`, `L`, `CPT_risk`), and `bin/sdlc-skillscan`.
6. **Phase 6 — Instrument Evolution & Unhobbling**: Verify OTel GenAI tracing (`.sdlc/traces/`), register `ablatable` entries in `.harness/manifest.yaml`, and schedule 90-day / model-upgrade Unhobbling ablation via `bin/sdlc-unhobble`.

## Gotchas
- Keep simultaneous active skills per role `<=3` (SkillsBench: 2–3 focused skills yield +19–20 pp vs >=4 skills dropping to +5–10 pp).
- Never duplicate `AGENTS.md` rules into `.cursor/rules/*.mdc` without file-scoped `globs`.
