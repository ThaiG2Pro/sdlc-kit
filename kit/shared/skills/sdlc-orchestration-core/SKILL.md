---
name: sdlc-orchestration-core
description: >-
  Orchestrates active SDLC change lifecycle: handles phase transition (S1-S6), passing
  quality gate checks (SPEC_LOCK, DESIGN_REVIEW, BUILD, QA, RELEASE), capability-matched
  model_tier routing (frontier-lean default vs mid-tier-structured), and unattended
  circuit-breakers via SQLite. Use when starting, resuming, gating, or routing a feature,
  cr, rebuild, bugfix, hotfix, spike, or tech-debt change. Do NOT trigger for single-file
  ad-hoc questions, direct unit test authoring, or unrelated refactors.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "orchestration"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# SDLC Orchestration Core (v3.0)

## 1. Single Source of Truth
- All pipeline state, specs, design contracts, test proofs, and 4-layer memory live in the **SQLite Context Engine** (`sdlc_*` MCP tools or `bin/sdlc-ctx`).
- Legacy Markdown baton files (`_handoff.md`, `_state.json`, `_decisions.jsonl`) are retired. Export Markdown only on demand via `bin/sdlc-ctx sync export`.

## 2. Capability-Matched Topology (`model_tier`)
- **`frontier-lean` (Default)**:
  - For `scope=tiny`, `bugfix`, `hotfix`, or low-risk `tech-debt`: use Prompt Chaining + Deterministic Gate (1 direct build pass with `bin/sdlc-test-run` proof + 1 independent QA verification) instead of spawning 4 separate subagents.
  - Enable full 4-role isolation (`analyst -> architect -> developer -> qa`) for `scope=standard` high-risk work (Auth/Billing/DB Schema/Public API) or `rigor=full`.
- **`mid-tier-structured`**: Always run explicit phase handoffs and structured role isolation across S1–S6.

## 3. Gate Governance & Circuit Breaker
At each gate (`SPEC_LOCK`, `DESIGN_REVIEW`, `BUILD`, `QA`, `RELEASE`):
1. Run `sdlc_manage_lifecycle(action="gate_inspect", change_id="<id>", gate_name="<gate>")`.
2. If `can_pass == false` -> surface exact blockers and stop (or route back to responsible role in autonomous mode).
3. In autonomous `/goal` mode, enforce `max_fix_loops: 3` for `S4-FIX <-> S5`. On environment/tool failure or loop exhaustion, call `sdlc_manage_lifecycle(action="report_harness_problem", ...)` and halt cleanly.
4. On approval: `gate_pass` -> `transition`.

## Gotchas
- Never bypass `gate_inspect` or self-approve gates in interactive mode.
- Never write product code or phase deliverables from the orchestrator role; delegate to the owning role.
- When `docs/` or `context/*.md` conflicts with existing source code, follow the real source code unless explicitly tagged `[MIGRATION_TARGET]`.
