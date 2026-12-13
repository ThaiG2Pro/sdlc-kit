# {{PROJECT_TITLE}} — SDLC Kit v3.0 (Antigravity)

Lean, scientific multi-target SDLC harness backed by the **SQLite Context Engine** (8 Chunky MCP `sdlc_*` tools, ~1.5ms; CLI `bin/sdlc-ctx`). See root [AGENTS.md](./AGENTS.md) for the complete compressed skill index and verified harness commands.

## 1. Execution Modes (`model_tier: frontier-lean` Default)
- **Interactive (Default)**: Switch to `/agents <role>` (`analyst`, `architect`, `developer`, `qa`, `onboarder`, `intake`, `context-refresh`).
- **Orchestrated**: Use `sdlc-full` (feature/cr/rebuild) or `sdlc-fast` (bugfix/hotfix). In `frontier-lean`, `scope=tiny` and `bugfix` avoid unnecessary 4-role handoff overhead while keeping deterministic test proofs and QA gates intact.

## 2. Core Invariants
1. **Code-Over-Docs Precedence (Xu & Wu)**: Live source code wins over stale `context/*.md` or `docs/` unless marked `[MIGRATION_TARGET]`; report conflicts at the end.
2. **Deterministic Guards**: Write-fence (`check-write-path.py`), shell guard (`check-shell-command.py`), secret & Engine Isolation (`check-read-and-secrets.py`), fast syntax lint (`post-edit-fast-lint.py`), and Stop loop-limit (`verify-stop-gate.py`) run in `.agents/hooks.json`.
3. **8 Chunky MCP Tools**: `sdlc_manage_lifecycle` · `sdlc_record_spec_bundle` · `sdlc_record_design_bundle` · `sdlc_get_work_context` · `sdlc_submit_task_result` · `sdlc_audit_and_verify` · `sdlc_flex_patch` · `sdlc_inspect_query`.
4. **Human Supremacy**: Never self-answer high-risk clarifications, self-approve interactive gates, or auto-apply evolution proposals.

## 3. Surgical Context Reads (by Role)
| File | Analyst | Architect | Developer | QA |
|---|:-:|:-:|:-:|:-:|
| `context/project.md` + `glossary.md` | ✓ | – | – | – |
| `context/stack.md` + `conventions.md` | – | ✓ | ✓ | ✓ |
| `context/architecture.md` | – | ✓ | ✓ | – |
| `.agents/steering/security.md` | ✓ | ✓ | – | – |
