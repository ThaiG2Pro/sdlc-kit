---
name: fastapi-testing
description: >-
  Guides AC-linked pytest-asyncio TDD and httpx AsyncClient integration test authoring
  for FastAPI endpoints and services using real test DB transactions. Use during S4 Build,
  S4-FIX regression proof, or S5 QA verification in FastAPI projects. Do NOT trigger for
  Alembic schema authoring or S1-S3 specification work.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "fastapi"
---

# FastAPI Testing & AC-Linked Verification

## 1. Test Structure & AC Traceability
- Embed `AC-xxx` in every test function name (`test_ac_001_create_order_returns_201`).
- Use `httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")` with `pytest-asyncio`.
- Never mock the database in integration tests; isolate each test via rolled-back DB transaction or isolated test schema.

## 2. Execution via Context-Saving Proof Wrapper
- Run module tests through `bin/sdlc-test-run --change "<id>" --task "<T>" --failfast -- pytest <path>`.
- For bugfixes, verify Forward/Reverse regression (`bin/sdlc-test-run --verify-regression ...`) before submitting.

## Gotchas
- `httpx>=0.28` removed `AsyncClient(app=app)` in favor of `ASGITransport(app=app)`.
- Override `get_db` via `app.dependency_overrides` and always clear overrides in fixture teardown to prevent cross-test leakage.
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (deprecated httpx kwarg + hollow status-only check):**
```python
async with AsyncClient(app=app, base_url="http://test") as ac:
    res = await ac.post("/orders", json={})
    assert res.status_code == 201  # no DB assertion, no AC-ID
```
**DO (ASGITransport + AC-ID + DB persistence check):**
```python
async def test_ac_001_create_order_persists_row(async_client, db_session):
    res = await async_client.post("/api/v1/orders", json={"amount": 100})
    assert res.status_code == 201
    assert await db_session.get(Order, res.json()["id"]) is not None
```

## Falsifiable Definition of Done
1. `bin/sdlc-test-run --change "<id>" --task "<T>" --failfast -- pytest <path>` exits `0` with a real HMAC `proof_id`.
2. `check_test_legality.py --paths <test_files>` exits `0` and all `app.dependency_overrides` are cleared on teardown.
