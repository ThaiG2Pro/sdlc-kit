---
name: nestjs-testing
description: >-
  Guides AC-linked Jest/Supertest unit and integration test authoring for NestJS
  services, guards, and controllers using real test databases and regression proofs.
  Use during S4 Build, S4-FIX, or S5 QA in NestJS projects. Do NOT trigger for TypeORM
  migrations or S1-S3 planning.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "nestjs"
---

# NestJS Testing & AC-Linked Verification

## 1. Unit vs Integration Discipline
- Include `AC-xxx` in every `it('... (AC-001)', ...)` block.
- Unit tests mock only external I/O boundaries; integration tests boot `Test.createTestingModule(...)` against a real test database (never mock the DB in integration tests).
- Assert both HTTP response contract AND persisted DB side-effects.

## 2. Execution via Proof Wrapper
- Run scoped tests via `bin/sdlc-test-run --change "<id>" --task "<T>" --failfast -- npx jest <path>`.
- For bugfixes, run `bin/sdlc-test-run --verify-regression ...` before calling `submit_bug_fix`.

## Gotchas
- Forgetting `await app.close()` in `afterAll` leaves open DB/Redis handles and hangs Jest.
- Testing only `expect(res.status).toBe(200)` without checking payload/DB mutations fails QA hollow-test audit.
