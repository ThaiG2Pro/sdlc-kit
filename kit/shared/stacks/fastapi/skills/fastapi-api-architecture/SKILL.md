---
name: fastapi-api-architecture
description: >-
  Guides FastAPI S3 REST API design, Pydantic v2 request/response schemas, OpenAPI
  contract fidelity, dependency injection boundaries, and consistent HTTP error
  envelopes aligned with context/conventions.md. Use during S3 Design or API contract
  review in FastAPI projects. Do NOT trigger for Alembic migrations, pytest authoring,
  or frontend UI work.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "fastapi"
---

# FastAPI API & Architecture Patterns

## 1. Contract-First Schemas (Pydantic v2)
- Separate `Create`, `Update`, and `Response` schemas (`model_config = ConfigDict(from_attributes=True)`).
- Validate external inputs strictly at the router boundary; never expose ORM models directly in responses.
- Keep HTTP status codes explicit (`201 Created`, `204 No Content`, `409 Conflict`, `422 Unprocessable Entity`) and register error responses in OpenAPI.

## 2. Dependency Injection & Layering
- Routers parse/validate input and delegate to Services via `Depends(...)`; routers never run raw SQLAlchemy queries.
- Enforce auth/RBAC and resource-ownership checks inside dependencies before business logic executes.

## Gotchas
- Pydantic v2 replaces `.dict()` / `orm_mode = True` with `.model_dump()` / `ConfigDict(from_attributes=True)`.
- Never bind mutable defaults (`list`/`dict`) in FastAPI query/body parameters.
