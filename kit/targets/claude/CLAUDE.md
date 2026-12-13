# {{PROJECT_TITLE}} — SDLC Kit v3.0 (Claude Code)

@../AGENTS.md

## Claude Code Entry Points
- **Full flow** (`feature` · `cr` · `rebuild`, S1→S6): `claude --agent sdlc-full <slug>`
- **Fast track** (`bugfix` · `hotfix`, S4→S6): `claude --agent sdlc-fast bugfix <slug>`
- **Single role**: `/analyst` · `/architect` · `/developer` · `/qa` · `/onboarder` · `/intake` · `/context-refresh`
- **Health check**: `bin/sdlc-doctor --target claude`
