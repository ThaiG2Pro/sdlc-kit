---
name: build-verify
description: >-
  Guides S4 Build, S4-FIX Bug Remediation, and S6 Release/Archive with deterministic
  `bin/sdlc-test-run` execution proofs, Forward/Reverse regression verification for bugfixes,
  OWASP touched-file security checks, and clean release archiving. Use when implementing
  locked S3 tasks, fixing QA bugs, or releasing changes. Do NOT trigger for S1-S2 spec
  authoring, S3 architecture design, or independent S5 QA sign-off.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  phase: "S4-S6"
  target_runtimes: "agy,claude,codex,cursor,kiro"
---

# Build & Verify (S4 Build · S4-FIX · S6 Release)

## 1. S4 Fast Build Loop
1. Fetch active task + mapped ACs + Sprint Contract + Layer-4 memory digest in 1 call: `sdlc_get_work_context(change_id="<id>")`.
2. Implement strictly within the locked design. High-risk gap -> `sdlc_flex_patch` or ask user; low-risk detail -> sensible default.
3. Write **AC-linked tests** (`AC-xxx` in test names; cover happy + error paths; never mock DB in integration tests).
4. Execute tests through the context-saving wrapper to generate an HMAC-signed proof:
   `bin/sdlc-test-run --change "<id>" --task "<T>" --failfast -- <test_cmd>`
5. Complete task with the real `proof_id` and `exit_code=0`:
   `sdlc_submit_task_result(action="complete", change_id="<id>", task_id="<T>", test_cmd="<cmd>", exit_code=0, proof_id="PRF-...")`

## 2. Pre-Gate Quick Check (Before BUILD Gate)
- All tasks `COMPLETED` with verified `proof_id` (self-declared `test_cmd="manual"` is rejected by the engine).
- OWASP touched-file check: no hardcoded secrets, boundary input validation, parameterized queries, RBAC/IDOR checks, no PII in logs.

## 3. S4-FIX & Forward/Reverse Bugfix Proof
1. Query open bugs: `sdlc_inspect_query(action="query_table", table="qa_bugs", change_id="<id>")`.
2. Fix in severity order (`CRITICAL -> HIGH -> MEDIUM`).
3. Prove the regression test fails pre-fix and passes post-fix:
   `bin/sdlc-test-run --verify-regression --change "<id>" --bug "<BUG-ID>" --code-paths "<prod_files>" -- <test_cmd>`
4. Submit fix via `sdlc_audit_and_verify(action="submit_bug_fix", ..., red_proof_id="PRF-...", green_proof_id="PRF-...")`.

## 4. S6 Release & Archive
1. Confirm QA gate `PASSED` (0 Critical/High bugs, 0 hollow tests).
2. Verify DB migration & rollback steps; optionally export Markdown via `bin/sdlc-ctx sync export` and archive.

## Gotchas
- Passing `test_cmd="manual"` or omitting `exit_code` raises a deterministic `StateMachineException`.
- On PASS, `bin/sdlc-test-run` prints 2 compact lines and stores full logs under `.sdlc/logs/` to prevent Context Rot.
