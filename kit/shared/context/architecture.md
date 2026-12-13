# {{PROJECT_TITLE}} — Architectural Invariants (<=80 lines)

> Do NOT paste static directory trees or generic framework explanations (live source code wins over stale docs unless tagged `[MIGRATION_TARGET]`). Record ONLY non-inferable layer boundaries and recurring pitfalls.

## Layer & Dependency Invariants
- `<!-- TODO: e.g., controllers never import ORM repositories directly -->`

## Transaction & Idempotency Rules
- `<!-- TODO: e.g., multi-table writes require DB transaction + idempotency key -->`

## Fragile Modules / Git Hotspots (`bin/sdlc-forensics`)
- `<!-- TODO: modules with recurring bug/revert history -->`
