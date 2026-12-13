---
name: nextjs-frontend-architecture
description: >-
  Guides Next.js App Router component composition, Server vs Client Component boundaries,
  Figma Code Connect mapping, form validation, and error/loading state patterns aligned
  with React + MUI + TypeScript conventions. Use during S3 UI design or S4 Next.js
  implementation. Do NOT trigger for backend APIs, DB migrations, or S5 visual QA diffs.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "nextjs"
---

# Next.js Frontend Architecture & Component Patterns

## 1. Server vs Client Boundaries (App Router)
- Default to Server Components for data fetching and static shells; add `'use client'` only at leaf interactive components (forms, dialogs, charts, state hooks).
- Keep all UI states explicit per `docs/extra-docs/<ticket>/ui/*.md`: `default`, `loading`, `empty`, and `error`.
- Validate form inputs with typed schemas (Zod/React Hook Form) and map API validation errors directly to field helpers.

## 2. Figma Code Connect Reuse
- Search existing design-system components before authoring custom primitives; reuse `@core/components/` and shared hooks.

## Gotchas
- Importing browser-only chart libraries (ApexCharts) without `next/dynamic(..., { ssr: false })` crashes SSR hydration.
- Never pass unserialized Date/class instances across Server-to-Client Component props.
