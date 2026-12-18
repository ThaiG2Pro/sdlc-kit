---
name: nestjs-backend-data
description: >-
  Guides NestJS S4 service/repository patterns, TypeORM + PostgreSQL query optimization,
  indexing, transactional integrity, and zero-downtime database migrations. Use when
  implementing NestJS services, PostgreSQL queries, or TypeORM migrations. Do NOT trigger
  for S1-S2 specs, OpenAPI-only design, or Jest test generation.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "nestjs"
---

# NestJS Backend, PostgreSQL & Safe Migrations

## 1. Service Layer & PostgreSQL Patterns
- Keep controllers thin; encapsulate domain invariants in injectable Services and data access in Repositories.
- Wrap multi-table writes in `dataSource.transaction(async (em) => ...)` and use pessimistic locks (`pessimistic_write`) on balance/quota rows.
- Always parameterize `QueryBuilder` bindings (`:param`, `{ param }`); index foreign keys and high-selectivity `WHERE` columns (`CONCURRENTLY` in production).

## 2. Zero-Downtime TypeORM Migrations
- Never run `synchronize: true` outside local throwaway tests.
- Set `SET lock_timeout = '3s'` on DDL migrations; use expand-contract for column drops/renames and always write a reversible `down()`.

## Gotchas
- `CREATE INDEX CONCURRENTLY` cannot run inside a transaction block — set `transaction = false` on that TypeORM migration class.
- Missing `await` on `queryRunner.release()` leaks PostgreSQL connection pool slots under load.
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (CONCURRENTLY inside transaction + string interpolation):**
```ts
// Fails in Postgres if transaction = true (default)
await queryRunner.query(`SELECT * FROM orders WHERE status = '${status}'`);
```
**DO (transaction = false for CONCURRENTLY + lock_timeout + parameterized query):**
```ts
export class AddOrdersStatusIdx implements MigrationInterface {
  transaction = false;
  async up(qr: QueryRunner) {
    await qr.query("SET lock_timeout = '3s'");
    await qr.query("CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_orders_status ON orders(status)");
  }
}
```

## Falsifiable Definition of Done
1. `synchronize` is `false` outside throwaway tests and every migration implements a reversible `down()`.
2. Multi-table writes run inside `dataSource.transaction(...)` with parameterized QueryBuilder bindings.
