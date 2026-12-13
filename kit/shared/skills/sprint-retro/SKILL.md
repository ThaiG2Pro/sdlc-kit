---
name: sprint-retro
description: >-
  Runs user-triggered Loop-2 trace-driven retrospective, 4-layer memory Dreaming consolidation,
  and human-gated Meta-Harness evolution from raw OTel spans (`.sdlc/traces/`). Uses a strict
  2-stage workflow: 0-token Script Prep followed by isolated LLM reasoning on raw traces and source
  files. Use after S6 release when `bin/sdlc-ctx retro status` shows friction, hook blocks,
  recurring bugs, or unconsolidated notes. Do NOT trigger mid-sprint or on zero-friction changes.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "post-S6"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# Loop-2 Trace-Driven Retro & Memory Dreaming (User-Triggered)

## 1. User Pull Dashboard (Check Before Triggering)
Run the 0-token summary first so the user decides whether Loop 2 is warranted:
```bash
bin/sdlc-ctx retro status
```

## 2. Meta-Harness Evolution (2-Stage: Script Prep -> LLM Proposer -> Human Gate)
Per Meta-Harness (`arXiv:2603.28052`), **never** rely on canned script templates or high-level LLM summaries — inspect raw execution traces and harness source code directly:
1. **Stage 1 (Script Prep — 0 token):** Collect raw trace paths, error/deny spans, bugs, deviations, and incidents:
   ```bash
   bin/sdlc-ctx evolve prepare --change "<id>" --feedback "<1-line first-person friction note>"
   ```
2. **Stage 2 (LLM Proposer Reasoning):** Open the `raw_trace_file` (`.sdlc/traces/<id>.jsonl`) and the relevant harness files (`kit/shared/agents/scripts/`, `kit/shared/engine/`, `kit/shared/skills/`). Diagnose the concrete root cause, separate **Structural** (hook/script/engine) vs **Guidance** (`SKILL.md` / `AGENTS.md`) lanes, and draft a concrete unified diff proposal in `.sdlc/evolution-proposals/EVO-<id>.md`.
3. **Stage 3 (Deterministic Gate + Human Approval):** Enforce the HarnessCompass Global Generalization Gate (blocks overfitting to change IDs, ticket IDs, or narrow feature filenames):
   ```bash
   bin/sdlc-ctx evolve validate --file ".sdlc/evolution-proposals/EVO-<id>.md" --change "<id>"
   ```
   Present the validated proposal + raw trace citations to the user for manual PR approval.

## 3. 4-Layer Memory "Dreaming" (2-Stage: Script Prep -> LLM Dreamer -> Wiki Persist)
1. **Stage 1 (Script Prep — 0 token):** Prune Layer-2 notes pointing to deleted files (`STALE`) and group active notes + existing Layer-3 Wiki topics:
   ```bash
   bin/sdlc-ctx memory dream-prep
   ```
2. **Stage 2 (LLM Dreamer Synthesis):** For each packet in `synthesis_packets`, cross-check against raw traces, deduplicate semantically, resolve old-vs-new contradictions, and write cohesive Wiki prose. Persist each synthesized topic:
   ```bash
   bin/sdlc-ctx memory wiki-put --role "<role>" --topic "<tag>" --note-ids "<id1,id2>" --markdown "<synthesized_wiki>"
   ```
3. If `promotion_candidates` lists patterns seen across `>=2` distinct changes, propose promoting them to a deterministic script/linter or `SKILL.md ## Gotchas` for human approval.

## Gotchas
- Never auto-edit `SKILL.md`, `AGENTS.md`, or hooks directly during retro (Who&When ICML 2025 guard: step-level attribution is <10%). Always stop at the Human Gate.
- After any major model upgrade (or every 90 days), run `bin/sdlc-unhobble --triage` and schedule Phase B live ablation (`--ablate --runner "<cli>"`).
