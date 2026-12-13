---
name: laravel-backend-data
description: >-
  Guides Laravel S4 service/repository implementation, Eloquent query safety, DB
  transactions, queued jobs, and zero-downtime database migrations with rollback
  support. Use when building Laravel backend logic or schema migrations. Do NOT trigger
  for S1-S2 specs, API-only design, or PHPUnit test authoring.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "laravel"
---

# Laravel Backend & Safe Eloquent Migrations

## 1. Services, Eloquent & Transactions
- Wrap multi-model writes in `DB::transaction(...)` and use `lockForUpdate()` for balance/inventory updates.
- Prevent N+1 queries with explicit `with([...])` eager loading; use `DB::raw` only with bound parameters (`whereRaw('...', [$val])`).
- Keep side-effects (emails, webhooks) in queued jobs dispatched `afterCommit()`.

## 2. Zero-Downtime Migrations
- Always implement reversible `down()` methods; never drop or rename production columns in a single deploy (expand-contract).
- Chunk large data backfills (`chunkById(500)`) instead of loading entire tables into memory.

## Gotchas
- Dispatching a queued job inside `DB::transaction` without `->afterCommit()` causes workers to read uncommitted rows.
- Eloquent `$guarded = []` silently exposes sensitive columns like `is_admin` or `role`.
