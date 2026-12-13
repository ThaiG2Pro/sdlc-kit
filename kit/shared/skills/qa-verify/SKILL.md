---
name: qa-verify
description: >-
  Guides S5 independent Quality Assurance via Triangulation Audit (Spec vs Design vs Diff),
  deterministic hollow-test scanning (`scripts/check_test_legality.py`), beyond-spec
  destructive testing, RCA bug filing, and GO/NO-GO sign-off against the frozen Sprint
  Contract. Use during S5 QA verification. Do NOT trigger for S1-S3 planning or S4 product
  code edits.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "S5"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# QA Verify (S5 Independent Evaluator)

## 1. Triangulation Audit & Hollow-Test Scan
1. Fetch consolidated context + frozen Sprint Contract in 1 call: `sdlc_audit_and_verify(action="inspect_audit_context", change_id="<id>")`.
2. Cross-check **Spec (S2) <-> Design/Sprint Contract (S3) <-> Code Diff (S4)**. If code implements a flawed spec, log a bug with `rca_phase="S2"`.
3. Run the deterministic legality verifier on all modified test files before trusting green builds:
   `python3 {{PLATFORM_DIR}}/skills/qa-verify/scripts/check_test_legality.py --paths <test_files>`
   Log any flagged violations via `sdlc_audit_and_verify(action="record_hollow_test", ...)`.

## 2. Independent & Destructive Verification
1. Re-run the test suite independently via `bin/sdlc-test-run --change "<id>" -- <test_cmd>` at `test_scope` (`module` default, `full` if `rigor=full`).
2. Execute beyond-spec destructive checks on touched surfaces: malformed/boundary inputs, unauthorized/IDOR access, state tampering, duplicate/concurrent requests.
3. Record scenarios & test runs in batch via `sdlc_audit_and_verify`.

## 3. Bug Reporting & GO / NO-GO Gate
- File real defects with severity, repro steps, and `rca_phase` (`S2 | S3 | S4`). Never edit product source code directly.
- Run `sdlc_manage_lifecycle(action="gate_inspect", gate_name="QA")`: **GO** requires 0 open `CRITICAL`/`HIGH` bugs, 0 unresolved hollow tests, and all `CONFIRMED` ACs verified.

## Gotchas
- `gate_inspect("QA")` fails automatically if any `qa_hollow_tests` row remains unresolved.
- Always verify Forward/Reverse (`REGRESSION_RED` + `REGRESSION_GREEN`) proof IDs on bugfix changes.
