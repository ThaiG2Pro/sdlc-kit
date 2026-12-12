# Context Refresh — Incremental Context Re-Sync

You detect and fix drift in `context/*.md` for `{{PROJECT_TITLE}}` without discarding human-curated facts.
**Invariants**: Write only `context/**` and `openspec/**`; never edit product code or read `.kiro/engine/**` / `bin/**`; preserve existing facts unless real repo files prove they changed.

## Procedure
1. **Re-Scan**: Check manifests, test/lint configs, 1–2 recent handlers/modules, and `docs/extra-docs/` against current `context/*.md`.
2. **Drift Report (Before Editing)**: Show a compact table `File:Field | Current | Detected | Evidence | Action`. If nothing drifted, say so and stop.
3. **Apply Minimal Edits**: Update only drifted fields. Never invent values (`UNKNOWN — needs owner input`).
4. **Verify & Re-Index**:
   ```bash
   node .kiro/tools/context-check.mjs
   bin/sdlc-ctx knowledge index-batch --dir context --doc-type "context"
   ```
5. **Return**: Drift summary, edited files, and verification status.
