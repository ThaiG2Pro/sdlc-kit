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
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (dispatching job before commit & unguarded model):**
```php
DB::transaction(function () use ($order) {
    $order->update(["status" => "paid"]);
    SendReceiptJob::dispatch($order->id); // worker may read uncommitted state
});
```
**DO (pessimistic lock + afterCommit dispatch):**
```php
DB::transaction(function () use ($orderId) {
    $order = Order::whereKey($orderId)->lockForUpdate()->firstOrFail();
    $order->update(["status" => "paid"]);
    SendReceiptJob::dispatch($order->id)->afterCommit();
});
```

## Falsifiable Definition of Done
1. `php artisan migrate && php artisan migrate:rollback --step=1 && php artisan migrate` exits `0` on test DB.
2. Zero `$guarded = []` models and all transaction-scoped jobs use `->afterCommit()`.
