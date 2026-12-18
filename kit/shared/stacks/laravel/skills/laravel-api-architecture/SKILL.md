---
name: laravel-api-architecture
description: >-
  Guides Laravel S3 REST API design, FormRequest validation, JsonResource envelopes,
  Policies/RBAC authorization, rate limiting, and Scribe/OpenAPI documentation aligned
  with context/conventions.md. Use during S3 Design or API review in Laravel projects.
  Do NOT trigger for Eloquent migrations, PHPUnit testing, or frontend UI work.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "laravel"
---

# Laravel API & Architecture Patterns

## 1. Thin Controllers, FormRequests & Resources
- Validate all incoming payloads in dedicated `FormRequest` classes; pass `$request->validated()` to services (never `$request->all()`).
- Format all responses via `JsonResource` / `ResourceCollection` matching `context/conventions.md`.
- Enforce resource ownership via Laravel Policies (`$this->authorize(...)` / `Gate::authorize(...)`) to prevent IDOR.

## 2. Routing & Error Semantics
- Group versioned routes under `/api/v1/...`, attach explicit `throttle:` middleware, and let the global exception handler return consistent JSON error shapes without stack traces.

## Gotchas
- Never call `$request->all()` into `Model::create(...)` — mass-assignment vulnerabilities bypass validation.
- Keep `FormRequest::authorize()` explicit rather than returning `true` blindly on protected resources.
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (mass assignment & unformatted model):**
```php
public function store(Request $request) {
    return Order::create($request->all()); // bypasses validation & policy
}
```
**DO (FormRequest + Policy + JsonResource):**
```php
public function store(StoreOrderRequest $request, OrderService $svc): OrderResource {
    $this->authorize("create", Order::class);
    return new OrderResource($svc->create($request->validated()));
}
```

## Falsifiable Definition of Done
1. Every mutating endpoint validates via `FormRequest`, passes `$request->validated()`, and enforces a Policy check.
2. Versioned `/api/v1/...` routes attach `throttle:` middleware and return `JsonResource` envelopes.
