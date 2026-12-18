---
name: build-verify
description: >-
  Executes S4 implementation, S4-FIX bug remediation, and S6 release archiving
  with cryptographic HMAC test execution proofs and regression verification.
  Use when coding locked S3 tasks, fixing QA bugs, or releasing verified
  changes. Do NOT trigger for S1-S2 specs, S3 design, or independent S5 QA.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "S4-S6"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# Build & Verify (S4 Build · S4-FIX · S6 Release)

## 1. Opening Contract & Hard Invariants (Primacy Zone)
- **Deliverable**: Production code + AC-linked tests + real HMAC `proof_id` (`PRF-...`) recorded in SQLite via `sdlc_submit_task_result` (and Forward/Reverse proofs for every `bugfix`).
- **Hard Stop Conditions**: STOP and call `sdlc_flex_patch` or ask the user if you hit a high-risk design gap (DB schema, Auth/RBAC, Billing, Public API).
- **Immutable Laws**:
  - Never pass `test_cmd="manual"`, omit `exit_code`, or declare completion without a real `bin/sdlc-test-run` `proof_id`.
  - Never weaken or delete existing assertions to make a failing suite pass (reward hacking).
  - Never touch `.env*` secrets or harness files (`.agents/**`, `.harness/**`, `bin/sdlc-*`).

## 2. S4 Build, S4-FIX & S6 Release Protocol
### Step 1: Fetch Context & Implement Within Design (Medium Freedom)
1. Fetch active task + mapped ACs + `handoff` (`reading_order`, `file_summaries`) + Sprint Contract + Layer-4 memory digest in 1 call: `sdlc_get_work_context(change_id="<id>")` (defaults to `response_format="concise"`).
2. **Surgical Read & Parallel Batching**: Trust `handoff.file_summaries` for unchanged context; read targeted `StartLine`/`EndLine` ranges for files >200 lines (never full-read unchanged files repeatedly). Batch independent reads/edits in parallel tool calls per turn.
3. Write clean code and **AC-linked behavioral tests** (`AC-xxx` in test names; cover happy + error paths; never mock DB in integration tests).

**Anti-Pattern (DON'T — hollow test & self-declared completion):**
```python
def test_refund():
    assert True  # hollow! Caught by check_test_legality.py
# Calling sdlc_submit_task_result(test_cmd="manual", exit_code=0) -> StateMachineException
```
**Canonical Pattern (DO — AC-linked behavioral test + HMAC proof):**
```python
def test_ac_001_partial_refund_updates_balance_atomically(db_session):
    res = refund_service.create(db_session, invoice_id=inv.id, amount=250)
    assert res.status == "PENDING"
    assert db_session.get(Invoice, inv.id).refunded_amount == 250
```

### Step 2: Deterministic Test Proof (Low Freedom — Exact Command)
Run exact wrapper (prints 2-line PASS and offloads full log to `.sdlc/logs/` to prevent Context Rot):
```bash
bin/sdlc-test-run --change "<id>" --task "<T>" --failfast -- <test_cmd>
```
Complete the task (or 1–2 cohesive tasks verified by the same test run via `complete_batch` — avoid hoarding an entire sprint into one final batch so crash-recovery checkpoints stay fresh) with the emitted `proof_id`, `exit_code=0`, and optional S4->S5 `handoff` on the final wave:
```text
sdlc_submit_task_result(action="complete", change_id="<id>", task_id="<T>", test_cmd="<cmd>", exit_code=0, proof_id="PRF-...")
# Or batch cohesive wave tasks + S4->S5 handoff in 1 call (no per-task 'start' needed):
sdlc_submit_task_result(action="complete_batch", change_id="<id>", task_ids=["T1", "T2"], test_cmd="<cmd>", exit_code=0, proof_id="PRF-...", handoff={"reading_order": [...], "file_summaries": {...}})
```
Run OWASP touched-file check before BUILD gate: no hardcoded secrets, boundary validation, parameterized queries, RBAC/IDOR checks, no PII in logs.

### Step 3: S4-FIX Forward/Reverse Bugfix Proof (Low Freedom)
1. Query open bugs (`sdlc_inspect_query(action="query_table", table="qa_bugs", change_id="<id>")`) and fix in severity order (`CRITICAL -> HIGH -> MEDIUM`).
2. Prove regression test FAILS pre-fix (`REGRESSION_RED`) and PASSES post-fix (`REGRESSION_GREEN`):
   ```bash
   bin/sdlc-test-run --verify-regression --change "<id>" --bug "<BUG-ID>" --code-paths "<prod_files>" -- <test_cmd>
   ```
3. Submit via `sdlc_audit_and_verify(action="submit_bug_fix", ..., red_proof_id="PRF-...", green_proof_id="PRF-...")`.

### Step 4: S6 Release & Archive
Confirm QA gate `PASSED` (0 Critical/High bugs, 0 hollow tests), verify DB migration & rollback steps, optionally run `bin/sdlc-ctx sync export`, and archive.

## 3. Rationalization Counters & Red Flags
| Excuse You Might Think | Reality |
|---|---|
| "It's a 2-line fix; running `bin/sdlc-test-run` is overkill." | Engine rejects `test_cmd="manual"` and Stop hook blocks unfinished tasks. Always emit a real `proof_id`. |
| "The regression test obviously fails before my fix; skip `--verify-regression`." | Untested regressions frequently pass even on broken code. Forward/Reverse proof is mandatory for bugfixes. |
| "I'll loosen this old assertion temporarily so the suite turns green." | Modifying tests to hide regressions is reward hacking and fails S5 Triangulation + legality audit. |

**Red Flags (Stop Immediately)**: `assert True` / empty tests, editing unrelated tests to silence failures, hardcoded credentials, or stopping with an `IN_PROGRESS` task.

## 4. Falsifiable Definition of Done (Recency Zone)
Do not declare S4/S4-FIX complete until ALL four observable checks pass:
1. Every task in `task_graph` is `COMPLETED` with a verified HMAC `proof_id` (`exit_code == 0`).
2. Every `bugfix` / `S4-FIX` submission includes both `REGRESSION_RED` and `REGRESSION_GREEN` proof IDs.
3. Touched files pass `post-edit-fast-lint.py` syntax checks and OWASP quick-check (0 hardcoded secrets/PII logs).
4. `sdlc_manage_lifecycle(action="gate_inspect", gate_name="BUILD")` returns `can_pass: true`.
