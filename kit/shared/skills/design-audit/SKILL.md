---
name: design-audit
description: >-
  Guides S3 Technical Design and Cross-Artifact Audit via Search-First reuse,
  Adversarial Failure-Mode Sketching, atomic design persistence (`sdlc_record_design_bundle`),
  100% AC-to-Task traceability, and ATDD Sprint Contract locking. Use during S3 Design.
  Do NOT trigger for S1-S2 requirement elicitation, S4 code edits, or S5 QA verification.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "S3"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# Design Audit (S3 Technical Design)

## 1. Search-First & Code-Over-Docs
- Inspect the live codebase first: **Adopt** existing library/pattern > **Extend** > **Compose** > **Build** custom.
- Check `sdlc_inspect_query(action="query_bridge")` for existing service contracts. If `context/*.md` contradicts live code, follow live code unless marked `[MIGRATION_TARGET]`.

## 2. Adversarial Failure-Mode Sketch
- Before defining tasks, surface **>=2 concrete technical failure modes** missed by S2 (race condition, partial write, idempotency, permission bypass, lock timeout).
- If a high-risk spec gap blocks DB schema/auth/API contracts, stop and route back to S2.

## 3. Atomic Design Bundle & Sprint Contract (`sdlc_record_design_bundle`)
Persist all S3 artifacts in **1 chunky MCP call** (no multi-process shell loops):
- `adrs[]`: Non-trivial decisions with >=2 options, chosen option, and rationale.
- `schemas[]` & `endpoints[]`: Exact field types, constraints, and error status codes matching `context/conventions.md`.
- `tasks[]`: Ordered by dependency (`schema/domain -> service -> interface -> tests`), each with exact `file` path and `acs[]` mapping, ending with 1 verification checkpoint.
- `lock_sprint_contract: true` + `verification_commands[]`: Freezes the Generator-Evaluator ATDD contract.

## 4. DESIGN_REVIEW Gate
Run `sdlc_manage_lifecycle(action="gate_inspect", gate_name="DESIGN_REVIEW")` and confirm 0 orphan ACs.

## Gotchas
- Every `CONFIRMED` AC must map to >=1 task or `DESIGN_REVIEW` fails deterministically.
- Never include secret values or `.env` paths in `verification_commands`.
