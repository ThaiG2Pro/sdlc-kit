---
name: sprint-retro
description: >-
  Runs post-S6 trace-driven retrospectives, 4-layer memory Dreaming, and
  human-gated Delta evolution proposals from raw OTel spans. Use after S6
  release when `bin/sdlc-ctx retro status` shows friction, hook blocks,
  recurring bugs, or unconsolidated notes. Do NOT trigger mid-sprint or on
  zero-friction changes.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "post-S6"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# Loop-2 Trace-Driven Retro & Memory Dreaming (User-Triggered)

## 1. Opening Contract & Hard Invariants (Primacy Zone)
- **Deliverable**: Either a validated Delta evolution proposal (`.sdlc/evolution-proposals/EVO-<id>.md` with Replayable Evidence Card + Preserve Ledger) or synthesized Layer-3 Memory Wiki topics — always gated on human PR approval.
- **Hard Stop Conditions**: STOP if `bin/sdlc-ctx retro status` reports zero friction/unconsolidated notes, or if `evolve validate` rejects the proposal for overfitting or missing Preserve Ledger.
- **Immutable Laws**:
  - **Raw Traces First (Meta-Harness `arXiv:2603.28052`)**: Never diagnose from compressed summaries or canned templates; read raw `.sdlc/traces/<id>.jsonl` spans and harness source directly.
  - **Delta-Only Patching (ACE / SKILLREVISE)**: Never rewrite an entire `SKILL.md` from scratch (causes brevity bias & context collapse). Propose minimal unified diffs backed by a **Preserve Ledger**.
  - **Human Supremacy**: Never auto-edit `SKILL.md`, `AGENTS.md`, or hooks during retro (Who&When guard).

## 2. Execution Protocol
### Step 1: User Pull Dashboard (0-Token Check)
```bash
bin/sdlc-ctx retro status
```
Proceed only if friction, hook blocks, recurring bugs, or unconsolidated notes warrant Loop 2.

### Step 2: Meta-Harness Delta Evolution (Script Prep -> LLM Proposer -> Gate)
1. **Stage 1 (Script Prep — 0 token)**:
   ```bash
   bin/sdlc-ctx evolve prepare --change "<id>" --feedback "<1-line first-person friction note>"
   ```
2. **Stage 2 (LLM Proposer Reasoning)**: Open `raw_trace_file` (`.sdlc/traces/<id>.jsonl`) and relevant harness source files. Draft `.sdlc/evolution-proposals/EVO-<id>.md` containing:
   - **Replayable Evidence Card**: Exact trace span/line citation + generalized root cause (separate **Structural** hook/script vs **Guidance** `SKILL.md`/`AGENTS.md` lanes).
   - **Preserve Ledger**: Explicit list of existing passing behaviors/invariants that MUST NOT regress.
   - **Unified Delta Diff**: Minimal targeted edit (max 2–3 evolution rounds).
3. **Stage 3 (Deterministic Gate + Utility-Gated Selection)**:
   ```bash
   bin/sdlc-ctx evolve validate --file ".sdlc/evolution-proposals/EVO-<id>.md" --change "<id>"
   ```
   Verify non-regression on both Dev & Held-out eval suites (`validate_skills_ref.py`, `run_trigger_eval.py`, `run_paired_eval.py`) before presenting to the user.

### Step 3: 4-Layer Memory "Dreaming"
1. Run `bin/sdlc-ctx memory dream-prep` (0-token pruning of `STALE` notes pointing to deleted files).
2. Cross-check each `synthesis_packets` item against raw traces, resolve contradictions, and persist via `bin/sdlc-ctx memory wiki-put --role "<role>" --topic "<tag>" --note-ids "<id1,id2>" --markdown "<wiki>"`.
3. For patterns seen across `>=2` distinct changes (`promotion_candidates`), propose promoting them to a deterministic hook/script or `SKILL.md` for human approval.

## 3. Rationalization Counters & Red Flags
| Excuse You Might Think | Reality |
|---|---|
| "The retro summary is clear; I don't need to open `.sdlc/traces/<id>.jsonl`." | High-level summaries hide exact tool-call failures (Meta-Harness). Always inspect raw traces. |
| "I'll rewrite the whole `SKILL.md` to make it cleaner while adding this fix." | Full rewrites trigger brevity bias and silently erase hard-won edge cases. Use unified Delta diffs + Preserve Ledger. |
| "This fix is tiny; I'll edit `.agents/skills/` directly without a proposal." | Auto-editing harness files violates Human Supremacy and Who&When attribution safety. Stop at Human Gate. |

**Red Flags (Stop Immediately)**: Proposal mentioning specific ticket/change IDs (overfitting), missing `## Preserve Ledger` or `## Replayable Evidence Card`, or full-file rewrites.

## 4. Falsifiable Definition of Done (Recency Zone)
Do not conclude Loop-2 Retro until ALL observable checks pass:
1. `bin/sdlc-ctx evolve validate --file ".sdlc/evolution-proposals/EVO-<id>.md" --change "<id>"` returns `PASSED_FOR_HUMAN_REVIEW` (Generalization Gate + Evidence Card + Preserve Ledger passed).
2. Every proposal cites exact raw trace spans and awaits explicit human PR approval (0 direct edits to harness files).
3. After any major model upgrade (or every 90 days), `bin/sdlc-unhobble --triage` is run and Phase B ablation scheduled if overdue.
