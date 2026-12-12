---
name: qa-verify
description: High-signal S5 QA Verification — Triangulation Audit (Spec vs Design vs Diff), independent test execution, destructive beyond-spec checks, bug RCA, and GO/NO-GO sign-off.
---

# QA Verify (S5 Quality Assurance)

## 1. Triangulation Audit (Do Not Rubber-Stamp)
Fetch context in 1 call: `sdlc_audit_and_verify(action="inspect_audit_context", change_id="<id>")`.
Cross-check **Spec (S2) ↔ Design (S3) ↔ Code Diff (S4)**:
- If code faithfully implements a flawed/insecure spec, file a `SPEC_DEFECT` bug back to S2/S3.
- Check for hollow tests (tests that pass without asserting real behavior).

## 2. Independent & Destructive Verification
1. Re-run tests independently at `test_scope` (`module` by default, `full` if `rigor=full`) using commands from `context/stack.md`.
2. Design and execute **beyond-spec destructive tests** for touched surfaces:
   - Invalid/malformed inputs, boundary values, null/empty payloads.
   - Unauthorized/cross-tenant access, state tampering, duplicate/concurrent requests.
3. Record scenarios & results in batch via `sdlc_audit_and_verify` (`create_scenarios_batch`, `record_tests_batch`).

## 3. Bug Reporting & RCA
For every real defect, log via `sdlc_audit_and_verify(action="report_bug", ...)`:
- Severity (`CRITICAL` | `HIGH` | `MEDIUM` | `LOW`), concrete repro steps, expected vs actual, mapped `AC-*`, and root-cause phase (`S2` | `S3` | `S4`).
- Never edit product code to fix bugs; route fixes to `developer` (`S4-FIX`).

## 4. GO / NO-GO Gate
- Run `sdlc_manage_lifecycle(action="gate_inspect", gate_name="QA")`.
- **GO**: 0 open `CRITICAL`/`HIGH` bugs and all `CONFIRMED` ACs verified.
- **NO-GO**: list exact blocking bugs + routing (`S4-FIX` / `S3` / `S2`).
- In interactive mode, present verdict & evidence in chat and wait for human sign-off.
