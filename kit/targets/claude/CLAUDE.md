# {{PROJECT_TITLE}} — SDLC Kit (Claude Code)

Lean, high-velocity SDLC harness backed by the **SQLite Context Engine** (MCP `sdlc_*` or CLI `bin/sdlc-ctx`).

## Entry Points
- **Full flow** (`feature` · `cr` · `rebuild`, S1→S6): `claude --agent sdlc-full <slug>`
- **Fast track** (`bugfix` · `hotfix`, S4→S6): `claude --agent sdlc-fast bugfix <slug>`
- **Single role**: `/analyst` · `/architect` · `/developer` · `/qa` · `/onboarder` · `/intake` · `/context-refresh`

## Core Invariants
1. **Only `developer` writes product code** (`src/**`, `app/**`, `lib/**`). Enforced by `agent_type`-keyed PreToolUse hooks in `.claude/settings.json`.
2. **Context Engine = Single Source of Truth**: Use `sdlc_*` MCP tools or `bin/sdlc-ctx` (`change`, `gate`, `spec`, `task`, `qa`, `flex`, `sync`). Do not maintain legacy markdown baton files.
3. **Risk-Tiered Speed**: High-risk (Auth/Billing/Schema/Public API) → zero-guess; Low-risk → sensible default and keep moving.
4. **Human Supremacy**: Never self-answer clarifications or self-approve gates.

## Surgical Context Reads (by Role)
| File | Analyst | Architect | Developer | QA |
|---|:-:|:-:|:-:|:-:|
| `context/project.md` + `glossary.md` | ✓ | – | – | – |
| `context/stack.md` + `conventions.md` | – | ✓ | ✓ | ✓ |
| `context/architecture.md` | – | ✓ | ✓ | – |
| `.claude/steering/security.md` | ✓ | ✓ | – | – |
