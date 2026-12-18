---
name: fastapi-backend-data
description: >-
  Guides FastAPI S4 backend service/repository implementation, async SQLAlchemy 2.x
  session lifecycle, and zero-downtime Alembic database migrations with rollback safety.
  Use when implementing FastAPI services, repositories, or Alembic schema migrations.
  Do NOT trigger for S1-S2 specs, OpenAPI-only design, or pytest test generation.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "fastapi"
---

# FastAPI Backend & Async Data Migrations

## 1. Async SQLAlchemy 2.x Service & Repository Patterns
- Inject `AsyncSession` per request; commit at the service/unit-of-work boundary, never inside individual repository helpers.
- Use `select(...)` + explicit eager loading (`selectinload`/`joinedload`) to prevent async `MissingGreenlet` lazy-load crashes.
- Always parameterize queries; never interpolate untrusted input into `text(...)`.

## 2. Safe Alembic Migrations (Low Freedom)
- Generate migrations with `alembic revision --autogenerate -m "<slug>"` and inspect the diff before applying.
- Never drop/rename live columns in one step; use expand-contract (add nullable -> backfill -> enforce -> drop).
- Set `lock_timeout` on PostgreSQL DDL and verify `upgrade head` -> `downgrade -1` -> `upgrade head` in test DB.

## Gotchas
- Accessing an unloaded relationship on an async SQLAlchemy model raises `MissingGreenlet` at serialization time.
- Always import new ORM models in `alembic/env.py` (`target_metadata`) or autogenerate will silently emit empty migrations.
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (lazy load in async + locking DDL):**
```python
order = await session.get(Order, order_id)
return order.items  # MissingGreenlet crash
# op.add_column("orders", sa.Column("region", sa.Text(), nullable=False, server_default="vn"))
```
**DO (explicit eager load + expand-contract with lock timeout):**
```python
stmt = select(Order).options(selectinload(Order.items)).where(Order.id == order_id)
order = (await session.execute(stmt)).scalar_one()
# Alembic: op.execute("SET lock_timeout = '2s'") -> add nullable -> backfill -> NOT VALID -> VALIDATE
```

## Falsifiable Definition of Done
1. `alembic upgrade head && alembic downgrade -1 && alembic upgrade head` exits `0` on test DB.
2. Zero unparameterized `text(...)` interpolations and explicit `selectinload`/`joinedload` for async relationships.
