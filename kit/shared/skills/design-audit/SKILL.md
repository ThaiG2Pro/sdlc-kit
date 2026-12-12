---
name: design-audit
description: Fast S3 Technical Design & Cross-Artifact Audit — Search-First, Adversarial Failure-Mode Sketch, lean ADRs, and 100% AC-to-Task traceability.
---

# Design Audit (S3 Technical Design)

## 1. Search-First (Before Designing Custom Code)
Check the codebase and ecosystem first: **Adopt** existing library/pattern > **Extend** existing module > **Compose** > **Build** custom. Never reinvent existing utilities.

## 2. Adversarial Sketch (Challenge S2 Early)
Before writing schemas/tasks:
- Identify **≥2 concrete technical failure modes** (concurrency/race condition, partial write, idempotency, permission bypass) that S2 didn't cover.
- If a **critical spec gap** blocks high-risk contracts (DB schema, auth, public API), STOP and recommend returning to S2. Do not guess.

## 3. Lean Design Artifacts (Context Engine First)
Record directly via `bin/sdlc-ctx arch` and `bin/sdlc-ctx task create`:
- **ADRs** (`arch record-adr`): Only for non-trivial decisions. State Context, ≥2 Options (or 1-line rationale if `scope=tiny`), Chosen, and Known Downside.
- **Schemas & Endpoints** (`arch record-schema`, `arch record-endpoint`): Exact field types, constraints, and error status codes matching `context/conventions.md`.
- **Task Graph** (`task create`): Order by dependency (`schema/domain → service → interface → tests`). Every task MUST map to exact target `file` + `AC-*` IDs. End with 1 final verification checkpoint (2 if large).

## 4. DESIGN_REVIEW Gate Check
Run `sdlc_manage_lifecycle(action="gate_inspect", gate_name="DESIGN_REVIEW")` and verify:
- 100% of `CONFIRMED` ACs map to ≥1 task (0 orphan ACs).
- Endpoints, schemas, and tasks agree with zero naming/type drift.
- Zero unresolved high-risk contract ambiguities.
