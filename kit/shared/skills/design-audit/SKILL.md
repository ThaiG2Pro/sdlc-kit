---
name: design-audit
description: >-
  Authors and verifies S3 technical designs in SQLite with ADRs, schemas,
  endpoints, AC-traced tasks, and a locked Generator-Evaluator Sprint Contract.
  Use during S3 technical design or architecture review after SPEC_LOCK. Do NOT
  trigger for S1-S2 requirement elicitation, S4 code edits, or S5 QA verification.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "S3"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# Design Audit (S3 Technical Design)

## 1. Opening Contract & Hard Invariants (Primacy Zone)
- **Deliverable**: Atomic S3 design bundle (`adrs`, `schemas`, `endpoints`, AC-traced `tasks`, and locked `Sprint Contract`) persisted via `sdlc_record_design_bundle` with **0 orphan ACs**.
- **Hard Stop Conditions**: STOP and route back to S2 if a high-risk spec gap blocks DB schema, auth/RBAC, or public API contracts.
- **Immutable Laws**:
  - **Code-Over-Docs Precedence**: If `context/*.md` contradicts live source code, follow live source code (unless marked `[MIGRATION_TARGET]`) and report the drift.
  - **Search-First Reuse**: Prefer **Adopt** existing library/pattern > **Extend** > **Compose** > **Build** custom.
  - Never include raw secrets or `.env` paths in `verification_commands`.

## 2. Exploration, Verbalized Sampling & Atomic Design
### Step 1: Inspect Live Code & Surface Failure Modes (High Freedom)
1. Query `sdlc_inspect_query(action="query_bridge")` and any S2 `phase_handoff` first; inspect ONLY files relevant to the design surface (use targeted line ranges for files >200 lines; do not re-read configs already in `context/stack.md` or `file_summaries`).
2. **Adversarial Failure-Mode Sketch**: Identify **>=2 concrete technical failure modes** missed by S2 (race condition, partial write, idempotency, permission bypass, lock timeout).
3. **Verbalized Sampling for Non-Trivial ADRs**: Before locking an architectural choice, enumerate **>=2–3 genuinely distinct options** with explicit tradeoffs (not 1 strawman) to avoid mode-collapse defaults.

### Step 2: Author Grounded ADRs & Ordered Tasks (Medium Freedom)
**Anti-Pattern (DON'T — ungrounded & orphan ACs):**
```text
ADR-01: Use Redis because it is fast.
Tasks: T1 "Implement refund feature" (no file paths, no AC IDs, no verification command).
```
**Canonical Pattern (DO — concrete tradeoffs & 100% AC traceability):**
```text
ADR-01: Idempotency key storage — Options: [A: Postgres unique constraint (zero new infra), B: Redis TTL key (volatile)]. Chosen: A.
T1 [AC-001, AC-002]: Add `refunds` migration & unique `idempotency_key` (`migrations/0042_refunds.sql`).
T2 [AC-001, AC-003]: Implement `RefundService.create()` (`src/services/refund.py`, depends: [T1]).
T3 [CHECKPOINT]: Run `pytest tests/test_refund.py` via `bin/sdlc-test-run`.
```

### Step 3: Persist Atomic Bundle, Handoff & Freeze Sprint Contract (Low Freedom)
1. **Vertical-Slice Task Cap**: Group work into **3–5 cohesive vertical-slice tasks** (max 5 for `standard`, max 2 for `tiny`), ending in 1 verification checkpoint — never fragment into 8+ micro-tasks.
2. Use `endpoints[]` for HTTP REST APIs only (`GET|POST|PUT|PATCH|DELETE`); use `components[]` (`component_id`, `name`, `layer`, `responsibility`) for client-only/UI modules.
3. Call `sdlc_record_design_bundle` **once** with `adrs[]`, `schemas[]`, `endpoints[]`, `components[]`, `tasks[]`, `handoff: {reading_order: ["path:Lstart-Lend"], file_summaries: {path: summary}, key_decisions: [...], risky_areas: [...]}`, `lock_sprint_contract: true`, and exact `verification_commands[]`.
4. Run `sdlc_manage_lifecycle(action="gate_inspect", gate_name="DESIGN_REVIEW")`.

## 3. Rationalization Counters & Red Flags
| Excuse You Might Think | Reality |
|---|---|
| "This design is straightforward; I'll skip listing 2+ ADR options." | Single-option ADRs trigger typicality bias and hide lock/concurrency traps. Always compare >=2 real options. |
| "I'll map ACs to tasks broadly in S4 during coding." | `gate_inspect("DESIGN_REVIEW")` fails deterministically on any orphan `CONFIRMED` AC. |
| "The docs say the project uses pattern X, so I'll design for X without reading code." | Stale docs cause broken designs (Xu & Wu rule). Always verify against live source code first. |

**Red Flags (Stop Immediately)**: Orphan `CONFIRMED` ACs, tasks missing target file paths, secrets in `verification_commands`, or skipping live codebase inspection.

## 4. Falsifiable Definition of Done (Recency Zone)
Do not request `DESIGN_REVIEW` approval until ALL four observable checks pass:
1. `sdlc_manage_lifecycle(action="gate_inspect", gate_name="DESIGN_REVIEW")` returns `can_pass: true` with **0 orphan ACs**.
2. Every non-trivial ADR lists `>= 2` concrete options, chosen option, and rationale; `>= 2` technical failure modes are addressed.
3. Sprint Contract is frozen (`lock_sprint_contract: true`) with exact, secret-free `verification_commands[]`.
4. Every task has an explicit dependency order, target file path, and mapped `AC-xxx` IDs.
