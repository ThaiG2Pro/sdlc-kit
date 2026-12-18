---
name: laravel-testing
description: >-
  Guides AC-linked PHPUnit/Pest unit and feature testing for Laravel controllers,
  services, and policies with database isolation and regression verification. Use during
  S4 Build, S4-FIX, or S5 QA in Laravel projects. Do NOT trigger for schema migrations or
  S1-S3 planning.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "laravel"
---

# Laravel Testing & AC-Linked Verification

## 1. Feature & Unit Test Discipline
- Include `AC-xxx` in every test method name (`test_ac_001_unauthorized_user_gets_403`).
- Use `RefreshDatabase` (or `DatabaseTransactions`) with Model Factories; assert both HTTP status/JSON structure AND persisted DB state (`assertDatabaseHas` / `assertDatabaseMissing`).
- Fake external services (`Queue::fake()`, `Notification::fake()`, `Http::fake()`) rather than mocking Eloquent models.

## 2. Execution via Proof Wrapper
- Execute tests via `bin/sdlc-test-run --change "<id>" --task "<T>" -- php artisan test --filter=<Suite>`.
- For bugfixes, run `bin/sdlc-test-run --verify-regression ...` to prove Red-before-Green.

## Gotchas
- Calling `Queue::fake()` hides broken job serialization unless job payload assertions (`Queue::assertPushed(...)`) verify constructor arguments.
- Never assert only `$response->assertStatus(200)` without checking business state mutations (hollow test `H4`).
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (status-only hollow assertion):**
```php
public function test_create_order(): void {
    $this->postJson("/api/v1/orders", $payload)->assertStatus(201);
}
```
**DO (AC-ID + response envelope + DB persistence assertion):**
```php
public function test_ac_001_create_order_persists_record(): void {
    $res = $this->actingAs($user)->postJson("/api/v1/orders", $payload);
    $res->assertCreated()->assertJsonPath("data.status", "pending");
    $this->assertDatabaseHas("orders", ["id" => $res->json("data.id"), "user_id" => $user->id]);
}
```

## Falsifiable Definition of Done
1. `bin/sdlc-test-run --change "<id>" --task "<T>" -- php artisan test --filter=<Suite>` exits `0` with HMAC `proof_id`.
2. Every feature test verifies both HTTP contract and DB state (`assertDatabaseHas`/`assertDatabaseMissing`).
