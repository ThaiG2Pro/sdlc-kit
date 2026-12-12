---
title: SDLC Workflow
version: 2.0.0
scope: all-projects
inclusion: always
---

# SDLC Workflow (Lean S1→S6)

- **Single Source of Truth**: SQLite Context Engine (`sdlc_*` MCP tools / `bin/sdlc-ctx`). Never maintain parallel markdown baton files.
- **Role Invariant**: Only `developer` writes product code (`src/**`, `app/**`, `lib/**`). All other roles are read-only on product source.
- **Fast Pipeline**:
  - `feature` / `cr` / `rebuild`: S1–S2 (`analyst` → `SPEC_LOCK`) → S3 (`architect` → `DESIGN_REVIEW`) → S4 (`developer` → `BUILD`) → S5 (`qa` → `QA`) → S6 (`developer` → `RELEASE`).
  - `bugfix`: S4 → S5 → S6 | `hotfix`: S4 → S6 | `spike`: S1–S2 | `tech-debt`: S3 → S4 → S5 → S6.
- **Risk-Tiered Speed**:
  - **High-Risk** (Auth/RBAC, Billing, DB Schema, Public API): zero-guess — clarify or `sdlc_flex_patch`.
  - **Low-Risk** (internal naming, UI spacing, minor wording): sensible default, keep moving.
- **Human Supremacy**: Present concise Intent Mirroring at gates; never self-approve or fabricate answers in interactive mode.
