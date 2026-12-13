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
