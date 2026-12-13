# Phase 3 — Controls Matrix Allocation Reference

| Control Layer | Quadrant | Budget / Hard Limit | Use For | Avoid |
|---|---|---|---|---|
| **Root Map (`AGENTS.md`)** | Feedforward · Inferential | `<=100` lines, `<30 KiB` | Verified build/test commands, Xu & Wu code-over-docs rule, compressed skill index | Directory trees, prose architecture essays, code style guides |
| **Agent Skills (`SKILL.md`)** | Feedforward · Inferential | `<500` lines, `<5,000` tokens, `<=3` concurrent | Narrow repeatable phase/domain playbooks + Negative Triggers + `## Gotchas` | Dumping full manuals, mandatory security bans |
| **Scripts (`scripts/`)** | Execution · Computational | Non-interactive, `--help`, `--dry-run` | Deterministic validation, legality checks, migrations, proof generation | Making LLM do fragile parsing/math by hand |
| **Lifecycle Hooks** | Feedback / Gate · Computational | 3–8 core hooks, `failClosed: true`, `loop_limit` | Write-fence, secret blocking, Engine Isolation, fast syntax lint, Stop gate | 40+ noisy soft-preference hooks |
| **Sandbox Policy** | Boundary · OS/Kernel | Deny-first network, `allowUnsandboxedCommands: false` | Physical blast-radius containment | Relying on Markdown "Never touch .env" |
