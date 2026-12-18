---
name: sdlc-orchestration-core
description: >-
  Orchestrates the SDLC change lifecycle in SQLite across S1-S6, managing
  quality gates, capability-matched model_tier routing, and unattended
  circuit-breakers. Use when starting, resuming, gating, or routing a feature,
  cr, rebuild, bugfix, hotfix, spike, or tech-debt change. Do NOT trigger for
  single-file Q&A, direct unit test authoring, or unrelated refactors.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "orchestration"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# SDLC Orchestration Core (v3.0)

## 1. Opening Contract & Hard Invariants (Primacy Zone)
- **Deliverable**: Deterministic lifecycle progression in SQLite (`.sdlc/branches/<branch>.db`) with verified gate transitions and clean role delegation.
- **Hard Stop Conditions**: STOP and surface exact blockers whenever `gate_inspect` returns `can_pass == false`, when interactive human approval is required, or when `max_fix_loops: 3` is exhausted in autonomous `/goal` mode.
- **Immutable Laws**:
  - **Single Source of Truth**: All state, specs, Sprint Contracts, test proofs, and 4-layer memory live in SQLite (`sdlc_*` MCP tools / `bin/sdlc-ctx`). Never create legacy Markdown baton files (`_handoff.md`, `_state.json`).
  - **Zero Direct Coding**: Orchestrator roles (`sdlc-full`, `sdlc-fast`) never write product code or phase deliverables; always delegate to the owning role.
  - **Code-Over-Docs Precedence**: Live source code overrides stale `docs/` or `context/*.md` unless tagged `[MIGRATION_TARGET]`.

## 2. Capability-Matched Topology & Gate Governance
### Step 0: Git Branch / Worktree Isolation (Mandatory Before `init`)
- Check `git branch --show-current` and `sdlc.config.json` (`git.isolation`, `git.branch_naming`, `git.protected_branches`).
- If currently on a protected branch (`main`, `master`, `production`, `develop`, `release`) and `git.isolation != "none"`, **create an isolated branch BEFORE calling `sdlc_manage_lifecycle(action="init")`**:
  - `branch` (default): `git switch -c <type>/<slug>` (e.g. `git switch -c feature/user-auth`).
  - `worktree`: `git worktree add ../<repo>-<slug> -b <type>/<slug>`.
  - Resuming an existing change: `git switch <existing-branch>`.
- Switching branches automatically isolates `.sdlc/branches/<sanitized-branch>.db` so `AC-001`, `ADR-01`, `T1`, `TC-01` never collide across changes. (If `git.isolation == "none"` or multiple changes share a branch, prefix all IDs with a short change tag, e.g. `AC-UI-001`, `T-UI-1`.)

### Step 1: Select Topology by `model_tier` (Medium Freedom)
- **`frontier-lean` (Default)**:
  - `scope=tiny`, `bugfix`, `hotfix`, or low-risk `tech-debt`: use **Prompt Chaining + Deterministic Gate** (1 direct build pass with `bin/sdlc-test-run` proof + 1 independent QA pass) to avoid the `+55%` multi-subagent tax.
  - Low-risk `rigor=lite` `feature`/`cr` (UI/internal tools with no Auth/Billing/DB Schema/Public API): use **Lean 2-Agent Topology** (plan S1–S3 inline or in 1 pass, persist `handoff` with `reading_order` + `file_summaries` -> delegate S4 to `developer` -> delegate S5 to `qa`).
  - High-risk `scope=standard` (Auth/Billing/DB Schema/Public API) or `rigor=full`: enable full 4-role isolation (`analyst -> architect -> developer -> qa`).
- **`mid-tier-structured`**: Run explicit phase handoffs and role isolation across S1–S6.

### Step 1b: Cross-Agent Read & Session Hygiene (Anti-Bloat)
- Pass `change_id`, `handoff.reading_order`, and the exact scoped file list in every `invoke_subagent` brief so subagents never cold-scan the repo.
- If `context/stack.md` is still an un-onboarded template, capture stack/config facts once in `handoff.file_summaries` at kickoff so downstream roles do not each re-read `package.json`/`tsconfig.json`/build configs.
- **Heavy-Probe Context Quarantine**: Run light checks (`<= 3` short commands) inline. For heavy investigation (`> 3` probe commands, long logs, binary inspection, or live CLI/runtime experiments), isolate into a disposable subagent (`architect` for command-based technical spikes; `research` for read-only codebase/docs) and require a `<= 500`-token verified summary so raw dumps never pollute the orchestrator's main context.
- In `/goal` or multi-loop runs, spawn a **fresh** `developer` for `S4-FIX` and a **fresh** `qa` for Retest instead of resuming a 40+ turn session with bloated cached context.

### Step 2: Execute Deterministic Gate Protocol (Low Freedom)
At every gate (`SPEC_LOCK`, `DESIGN_REVIEW`, `BUILD`, `QA`, `RELEASE`):
1. In **interactive mode**, present the gate summary and obtain human approval first (use `gate_inspect` if you need to preview blockers before asking). Never self-approve gates interactively.
2. Once approved (or in autonomous `/goal` mode), call **`sdlc_manage_lifecycle(action="advance_gate", change_id="<id>", gate_name="<gate>")`** — this atomically runs `gate_inspect` (fail-closed) -> `gate_pass` -> canonical `transition` (`SPEC_LOCK->S3`, `DESIGN_REVIEW->S4`, `BUILD->S5`, `QA->S6`) in **1 call** instead of 3.
3. If `advance_gate` fails closed with violations -> surface exact blockers and stop (or route back to owning role in `/goal` mode).
4. In unattended `/goal` mode, enforce `max_fix_loops: 3` for `S4-FIX <-> S5`. On tool/env failure or loop cap, call `sdlc_manage_lifecycle(action="report_harness_problem", ...)` and halt cleanly.

## 3. Rationalization Counters & Red Flags
| Excuse You Might Think | Reality |
|---|---|
| "This tiny bugfix should still spawn Analyst, Architect, Developer, and QA to be safe." | In `frontier-lean`, spawning 4 subagents on tiny/bugfix work adds +55% cost with +0% accuracy. Use fast-track + deterministic proofs. |
| "All tasks look done, so I'll call `transition` without `gate_inspect`." | Bypassing `gate_inspect` hides orphan ACs, missing HMAC proofs, or unresolved hollow tests. |
| "I'll quickly patch that one typo in `src/` from the orchestrator session." | Orchestrator write-fence blocks product code edits (`exit 2`). Delegate to `developer`. |

**Red Flags (Stop Immediately)**: Self-approving gates in interactive mode, creating `_state.json`/`_handoff.md`, or looping `S4-FIX <-> S5` past 3 retries without `report_harness_problem`.

## 4. Falsifiable Definition of Done (Recency Zone)
Do not declare a lifecycle step complete until ALL three observable checks pass:
1. `sdlc_manage_lifecycle(action="gate_inspect", gate_name="<gate>")` returns `can_pass: true`.
2. Human approval is recorded before `gate_pass` in interactive mode (or circuit-breaker budget is respected in `/goal` mode).
3. `sdlc_manage_lifecycle(action="status")` reflects the updated phase with zero legacy baton files created.
