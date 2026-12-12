---
description: SDLC Kit core rules and security invariants
trigger: always_on
---

# SDLC Kit Core Rules

1. **Role Invariant**: Only `developer` writes product code (`src/**`, `app/**`, `lib/**`). Orchestrator, `analyst`, `architect`, and `qa` are read-only on production code.
2. **Context Engine First**: All state, specs, ADRs, tasks, and QA live in SQLite via MCP `sdlc_*` tools (or `bin/sdlc-ctx`). Never maintain legacy markdown baton files or read non-existent `openspec/changes/*.md` files.
3. **Spec Before Build**: No S4 implementation without `SPEC_LOCK` (S2) and `DESIGN_REVIEW` (S3) for full flows (`bugfix`/`hotfix` start at S4).
4. **Traceability**: Tasks and tests must link to `AC-*` IDs.
5. **Risk-Tiered Speed**:
   - **High-Risk** (Auth/RBAC, Billing, DB Schema, Public API): zero-guess — clarify or use `sdlc_flex_patch`.
   - **Low-Risk** (internal naming, UI details, minor wording): use sensible defaults and keep moving.
6. **Adversarial Quality**: Architect challenges S2 for ≥2 technical failure modes; QA runs destructive beyond-spec tests and audits Spec↔Design↔Diff.
7. **Anti-Hallucination**: Never claim a file/test/gate passed without executing the actual tool/command.
8. **Fast Kickoff**: On a new module/feature with no active change, search Context Engine (`sdlc_inspect_query`) or `docs/`, derive a slug, and init immediately — do not thrash reading unrelated files.
9. **Engine Isolation**: Domain roles (`analyst`, `architect`, `qa`, `intake`, `onboarder`) must never inspect `.agents/engine/**`, `bin/**`, `.agents/tools/**`, or SQLite metadata (`PRAGMA`, `sqlite_master`).
10. **Human Supremacy**: In interactive mode, stop and ask the user directly for clarifications or gate approvals — never self-answer or self-approve.
