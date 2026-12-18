---
name: qa-verify
description: >-
  Performs independent S5 QA verification against the frozen Sprint Contract,
  audits test legality for hollow tests, runs destructive checks, and issues
  GO/NO-GO verdicts. Use during S5 QA sign-off after BUILD passes. Do NOT
  trigger for S1-S3 planning or S4 product code edits.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "S5"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# QA Verify (S5 Independent Evaluator)

## 1. Opening Contract & Hard Invariants (Primacy Zone)
- **Deliverable**: Triangulation Audit (Spec <-> Design <-> Diff), deterministic hollow-test legality scan, independent test run + destructive verification, and a falsifiable **GO / NO-GO** verdict in SQLite.
- **Hard Stop Conditions**: STOP and issue **NO-GO** if ANY `CRITICAL`/`HIGH` bug, unresolved hollow test, or missing bugfix Forward/Reverse proof exists.
- **Immutable Laws**:
  - **Never edit product source code** (`src/**`, `app/**`, `lib/**`); QA may author test files under `test/**`, `tests/**`, `e2e/**`, `__tests__/**` only.
  - Never trust a developer's self-reported green summary without re-running tests independently and scanning test legality.

## 2. Independent Verification Protocol
### Step 1: Triangulation Audit & Hollow-Test Scan (Low Freedom)
1. Fetch consolidated context + `handoff` (`reading_order`, `file_summaries`) + frozen Sprint Contract in 1 call: `sdlc_audit_and_verify(action="inspect_audit_context", change_id="<id>")`.
2. **Diff-First Surgical Read**: Inspect `git diff` and `handoff.file_summaries` FIRST; read ONLY modified hunks and test files (use targeted line ranges for files >200 lines — never full-read unchanged legacy files or configs).
3. Cross-check **Spec (S2) <-> Design/Sprint Contract (S3) <-> Code Diff (S4)**. If code faithfully implements a broken spec, file a bug with `rca_phase="S2"`.
4. Run the deterministic legality verifier on ALL modified test files (exact command):
   ```bash
   python3 {{PLATFORM_DIR}}/skills/qa-verify/scripts/check_test_legality.py --paths <test_files>
   ```
   Log every violation via `sdlc_audit_and_verify(action="record_hollow_test", ...)`.

**Anti-Pattern (DON'T — rubber-stamping):**
```text
Developer passed pytest (12/12). Diff looks clean. Verdict: GO.
```
**Canonical Pattern (DO — adversarial triangulation):**
```text
1. check_test_legality.py flagged H2_ALWAYS_TRUE in tests/test_refund.py:44 -> logged hollow test.
2. Independent destructive check: Tenant B POST /refunds on Tenant A invoice returned 200 instead of 403 -> filed BUG-001 (CRITICAL, rca_phase=S4).
3. Verdict: NO-GO (route to S4-FIX).
```

### Step 2: Independent Execution & Beyond-Spec Destructive Checks (Medium Freedom)
1. Re-run tests independently via `bin/sdlc-test-run --change "<id>" -- <test_cmd>` at `test_scope` (`module` default, `full` if `rigor=full`).
2. Probe touched surfaces beyond happy-path ACs: malformed/boundary inputs, unauthorized/IDOR access, state tampering, duplicate/concurrent requests.
3. For `bugfix` changes, verify both `REGRESSION_RED` and `REGRESSION_GREEN` proof IDs exist in SQLite.
4. Record all scenarios, test runs, defects (with severity, repro steps, `rca_phase: S2|S3|S4`), hollow tests, and the final `verification` verdict in **1 atomic call** via `sdlc_audit_and_verify(action="submit_audit_bundle", change_id="<id>", scenarios=[...], test_runs=[...], bugs=[...], hollow_tests=[...], verification={...})` — this also returns `gate_qa` (`can_pass`, `violations`) directly so S5 takes 2 MCP calls total.

## 3. Rationalization Counters & Red Flags
| Excuse You Might Think | Reality |
|---|---|
| "Developer already ran `bin/sdlc-test-run`, so re-running is redundant." | Independent execution catches uncommitted drift, skipped suites, and environment-dependent flakes. |
| "The test file is small; I can visually tell there are no hollow tests." | Always run `check_test_legality.py` — deterministic AST checks catch subtle `H1/H2/H3/H5` violations. |
| "I spotted a tiny typo in `src/`; I'll fix it quickly myself." | QA write-fence forbids product code edits (`exit 2`). File the defect and route back to `developer`. |

**Red Flags (Stop Immediately)**: Any `check_test_legality.py` violation, weakened pre-existing assertions in `git diff`, missing IDOR/auth checks on mutated endpoints, or missing `REGRESSION_RED` proof on a bugfix.

## 4. Falsifiable Definition of Done (Recency Zone)
Do not issue **GO** until ALL four observable checks pass:
1. `python3 {{PLATFORM_DIR}}/skills/qa-verify/scripts/check_test_legality.py --paths <test_files>` exits with code `0` (0 unresolved `qa_hollow_tests`).
2. Independent `bin/sdlc-test-run` execution exited with code `0` at the required `test_scope`.
3. Beyond-spec destructive checks (boundary, auth/IDOR, concurrency) are recorded in `sdlc_audit_and_verify`.
4. `sdlc_manage_lifecycle(action="gate_inspect", gate_name="QA")` returns `can_pass: true` (0 open `CRITICAL`/`HIGH` bugs, all `CONFIRMED` ACs verified).
