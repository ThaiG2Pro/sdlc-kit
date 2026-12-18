---
name: nestjs-api-architecture
description: >-
  Guides NestJS S3 REST API design, DTO validation (`class-validator`), Guards/RBAC,
  and Swagger/OpenAPI decorator completeness (`@ApiTags`, `@ApiOperation`, `@ApiResponse`,
  `@ApiProperty`). Use during S3 Design or S5 API documentation verification in NestJS
  projects. Do NOT trigger for TypeORM migrations, Jest test authoring, or frontend UI.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "nestjs"
---

# NestJS API Architecture & OpenAPI Contract

## 1. DTO Validation & Security Guards
- Enable global `ValidationPipe({ whitelist: true, forbidNonWhitelisted: true, transform: true })`.
- Enforce authentication and resource ownership via `@UseGuards(...)` and custom RBAC decorators; never trust client-supplied `userId` or `tenantId`.
- Return explicit response DTOs (`@Exclude()` / `@Expose()`) — never leak raw TypeORM entities.

## 2. OpenAPI / Swagger Completeness
- Every controller carries `@ApiTags`; every handler carries `@ApiOperation` + explicit `@ApiResponse` for success and error codes (`400`, `401`, `403`, `404`, `409`); every DTO field carries `@ApiProperty` / `@ApiPropertyOptional`.

## Gotchas
- Missing `whitelist: true` on `ValidationPipe` silently lets extra fields reach repository updates.
- Fastify adapter (`@nestjs/platform-fastify`) differs from Express on raw body parsing and multipart handling — check `context/stack.md` before adding middleware.
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (raw entity return & trusting client tenantId):**
```ts
@Post()
create(@Body() body: any) { return this.repo.save(body); } // no DTO, no Guard, leaks entity
```
**DO (validated DTO + Guard + Swagger decorators):**
```ts
@ApiTags("orders")
@UseGuards(JwtAuthGuard, RolesGuard)
@Post()
@ApiOperation({ summary: "Create order" })
@ApiResponse({ status: 201, type: OrderResponseDto })
create(@CurrentUser() user: AuthUser, @Body() dto: CreateOrderDto): Promise<OrderResponseDto> {
  return this.orderService.create(user.tenantId, dto);
}
```

## Falsifiable Definition of Done
1. Global `ValidationPipe({ whitelist: true, forbidNonWhitelisted: true, transform: true })` is active and zero handlers leak raw entities.
2. Every controller/handler/DTO carries complete `@ApiTags`, `@ApiOperation`, `@ApiResponse`, and `@ApiProperty` decorators.
