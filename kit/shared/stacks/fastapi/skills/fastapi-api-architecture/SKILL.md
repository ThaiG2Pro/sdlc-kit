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
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (exposes ORM model & mutable default):**
```python
@router.post("/orders")
def create_order(tags: list[str] = [], db: Session = Depends(get_db)):
    return db.query(OrderORM).first()  # leaks ORM & raw query in router
```
**DO (Pydantic v2 response schema + DI service boundary):**
```python
class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str

@router.post("/orders", status_code=201, response_model=OrderResponse)
async def create_order(payload: OrderCreate, svc: OrderService = Depends(get_order_service)):
    return await svc.create(payload)
```

## Falsifiable Definition of Done
1. Every endpoint declares explicit `response_model` and status codes (`201`/`204`/`409`/`422`) with zero raw SQLAlchemy queries in routers.
2. Auth/RBAC and ownership checks run via `Depends(...)` before service logic executes.
