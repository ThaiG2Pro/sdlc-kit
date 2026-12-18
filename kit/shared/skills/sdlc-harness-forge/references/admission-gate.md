# Phase 2 — SkillAlchemy 3-Bucket Evidence Admission Gate

## Core Screening Question
Before adding any line to `AGENTS.md`, `context/*.md`, or `SKILL.md`, ask:
> **"If this line is removed, will the target model genuinely fail or be unable to infer it from the live codebase?"**

## 3-Bucket Classification
1. **`GENERAL_RULE`**: Backed by `>=2` time slices / commits OR a verified live command / non-negotiable security invariant; non-inferable from code; applies to `>=20%` of tasks -> allocate to **Hooks/Scripts** (if deterministic), **`AGENTS.md`**, or **`SKILL.md`**.
2. **`SCOPED_REFERENCE`**: Verified and error-prone without concrete examples, but needed in `<20%` of tasks -> place in **`references/<topic>.md`** (max 1 level deep; add a Table of Contents if >100 lines).
3. **`EXCLUDED`**: Generic pretraining advice ("write clean code", "handle edge cases"), static directory trees, README paraphrases (ETH Zurich +20% token penalty), or 1-off `SINGLETON_NOISE` -> delete completely.

## Mandatory Provenance Tags & CLI Syntax
Record every admitted rule via `bin/sdlc-ctx admission record` with `--bucket` (`GENERAL_RULE` | `SCOPED_REFERENCE` | `EXCLUDED`) and `--provenance-type` (`LIVE_CMD_PROBE` | `GIT_HOTSPOT` | `TRANSCRIPT_2X` | `VERSION_DOC` | `OWNER_CONFIRMED`):
```bash
bin/sdlc-ctx admission record --rule-id <id> --target <file> --bucket GENERAL_RULE|SCOPED_REFERENCE|EXCLUDED --provenance-type LIVE_CMD_PROBE --provenance-ref "<evidence>" --reason "<why non-inferable>" --summary "<short rule>"
```
