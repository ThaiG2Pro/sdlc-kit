---
name: nextjs-figma-to-vuexy
description: >-
  Converts Figma designs (via Figma MCP `get_design_context` + `get_screenshot`) into
  Vuexy Next.js TypeScript components using MUI v6, Tailwind CSS Logical Properties,
  Tabler icons, and `@core` primitives. Use during S4 frontend build when implementing a
  Figma URL for a Vuexy CMS screen. Do NOT trigger for non-Figma backend tasks, S1-S2
  specs, or S5 visual QA sign-off.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "nextjs"
---

# Figma to Vuexy Next.js Converter

## 1. Conversion Workflow
1. Fetch design context and screenshot via Figma MCP (`get_design_context`, `get_screenshot`) and cross-check `docs/extra-docs/<ticket>/ui/<screen>.md`.
2. Reuse existing `@core/components/` and MUI v6 primitives — consult `references/vuexy-component-catalog.md` for exact Tailwind Logical Properties, MUI `sx` tokens, Tabler icon classes, and ApexCharts dynamic imports.
3. Implement all 4 UI states (`default`, `loading`, `empty`, `error`) and verify `tsc --noEmit` + lint via `bin/sdlc-test-run`.

## 2. Core Styling Split
- **Layout & spacing**: Tailwind CSS Logical Properties (`flex`, `gap-4`, `is-full`, `pbe-0`, `mbe-4`, `pli-6`).
- **Theme colors & surfaces**: MUI `sx` theme tokens (`text.primary`, `background.paper`, `divider`) — never hardcode hex colors when a theme token exists.
- **Icons**: `<i className='tabler-{name}' />` via Iconify.

## Gotchas
- Never hardcode physical `ml-*`/`mr-*` when Vuexy expects logical `mis-*`/`mie-*` (breaks RTL support).
- Always load `AppReactApexCharts` with `next/dynamic(..., { ssr: false })`.
- See `references/vuexy-component-catalog.md` only when looking up specific component props or spacing tokens.
