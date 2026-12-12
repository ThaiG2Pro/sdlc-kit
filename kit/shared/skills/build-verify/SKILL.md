---
name: build-verify
description: High-velocity S4 Build, S4-FIX Bug Remediation, and S6 Release/Archive playbook — AC-linked tests, module-scoped verification, OWASP quick check, and clean release.
---

# Build & Verify (S4 Build · S4-FIX · S6 Release)

## 1. S4 Fast Build Loop
1. Fetch active task + mapped ACs in 1 call: `sdlc_get_work_context(change_id="<id>")`.
2. Implement strictly within the design.
   - **High-risk gap** (schema/auth/API): hot-patch via `sdlc_flex_patch` or ask user. Never guess.
   - **Low-risk detail**: pick sensible convention and keep moving.
3. Write **AC-linked tests**: include `AC-xxx` in test names; cover happy path + error/edge path. Never mock the DB in integration tests.
4. Run module-scoped tests + typecheck + lint (from `context/stack.md`).
5. Submit proof: `sdlc_submit_task_result(action="complete", change_id="<id>", task_id="<T>", exit_code=0, test_cmd="...", test_output="...")`.

## 2. Pre-Gate Quick Check (Before BUILD Gate)
- All tasks `COMPLETED` with exit code 0.
- **OWASP Quick Check** (touched files only): no hardcoded secrets, input validated at boundary, parameterized queries, auth/RBAC enforced, no PII in logs.
- Coverage meets `sdlc.config.json` threshold (skip coverage ceremony if `scope=tiny` or `hotfix`).

## 3. S4-FIX (Bug Remediation)
1. Query open bugs: `sdlc_inspect_query(action="query_table", table="qa_bugs", change_id="<id>")`.
2. Fix in severity order (`CRITICAL` → `HIGH` → `MEDIUM`).
3. Add a regression test reproducing the bug BEFORE/WITH the fix.
4. Re-run affected suite and update task/bug proof.

## 4. S6 Release & Archive
1. Verify QA gate passed (`GO`, 0 Critical/High bugs).
2. Review DB migrations (if any) and document rollback steps.
3. Export final snapshot if needed (`bin/sdlc-ctx sync export --change "<id>" --dir ./openspec/changes/<id>`) and transition to `S6` / archive.
