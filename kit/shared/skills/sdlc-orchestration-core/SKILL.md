---
name: sdlc-orchestration-core
description: Lean SDLC orchestration mechanics — Context Engine lifecycle, work-type routing, deterministic gates, and fast escalation.
---

# SDLC Orchestration Core

## 1. Single Source of Truth
- All pipeline state, specs, design, tasks, and QA live in the **SQLite Context Engine** (`sdlc_*` MCP tools or `bin/sdlc-ctx`).
- **Never** maintain parallel markdown baton files (`_handoff.md`, `_state.json`, `_decisions.jsonl`, `_progress.md`). Export markdown only on demand or at gates via `bin/sdlc-ctx sync export`.

## 2. Kickoff & Work Types (from `pipelines.json`)
1. Check active change: `sdlc_manage_lifecycle(action="status")`.
2. If none exists, derive a clean kebab-case slug and initialize:
   - `feature` / `cr` / `rebuild` → S1 → S2 → S3 → S4 → S5 → S6 (`cr` may skip S3 if no design change).
   - `bugfix` → S4 → S5 → S6 | `hotfix` → S4 → S6 | `spike` → S1 → S2 | `tech-debt` → S3 → S4 → S5 → S6.
3. **Git isolation**: if `sdlc.config.json → git.isolation != "off"` and on a protected branch, create a feature branch (`{type}/{slug}`) before S4 writes code.
4. **Rigor & Scope**: default `rigor=lite` (single-pass gates, module-scoped tests) for speed. Use `--rigor=full` only when explicitly requested for high-risk/critical work.

## 3. Gate Governance (Fast & Deterministic)
At each gate (`SPEC_LOCK`, `DESIGN_REVIEW`, `BUILD`, `QA`, `RELEASE`):
1. Run `sdlc_manage_lifecycle(action="gate_inspect", change_id="<id>", gate_name="<gate>")`.
2. If `can_pass == false` → show blockers and STOP (do not bypass unless user supplies an explicit reason).
3. If `can_pass == true`:
   - If `sdlc.config.json → gates.auto_pass == true` → pass gate and transition immediately.
   - Otherwise → present concise Intent Mirroring summary (In-Scope, Out-of-Scope, Top Risks) and ask the user for approval.
4. On approval:
   - `sdlc_manage_lifecycle(action="gate_pass", change_id="<id>", gate_name="<gate>", approver="human")`
   - `sdlc_manage_lifecycle(action="transition", change_id="<id>", phase="<next_phase>")`

## 4. Routing & Escalation
- **Interactive (default)**: guide the user to `/agents <role>` (`analyst`, `architect`, `developer`, `qa`) or hand off cleanly.
- **Autonomous batch**: only when explicitly asked ("chạy tự động" / "auto"), dispatch via `invoke_subagent`.
- **In-flight gaps**: use `sdlc_flex_patch` (`patch_req`, `supersede_adr`, `split_task`, `qa_mark_known_issue`) instead of restarting phases.
- **Bug disputes**: re-check against locked ACs in SQLite; route genuine spec bugs to `analyst`, design bugs to `architect`, code bugs to `developer`.
