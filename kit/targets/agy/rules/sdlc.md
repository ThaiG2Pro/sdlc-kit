# SDLC Kit Core Rules (v3.0)

1. **Code-Over-Docs Precedence (Xu & Wu Rule)**: When `context/*.md` or `docs/` contradicts live source code, follow the live source code and report the discrepancy — except blocks explicitly marked `[MIGRATION_TARGET]`.
2. **Role Invariant**: Only `developer` writes product code (`src/**`, `app/**`, `lib/**`). Enforced deterministically by `PreToolUse` hooks.
3. **Context Engine First**: All state, specs, Sprint Contracts, HMAC test proofs, and 4-layer memory live in SQLite via 8 chunky MCP `sdlc_*` tools (or `bin/sdlc-ctx`). Legacy Markdown baton files are retired.
4. **Capability-Matched Speed (`model_tier: frontier-lean` default)**: For `scope=tiny` / `bugfix` / `hotfix`, run Prompt Chaining + Deterministic Gate (`bin/sdlc-test-run`) without unnecessary 4-role subagent overhead.
5. **Anti-Self-Evaluation Bias**: Complete S4 tasks only with real `bin/sdlc-test-run` `proof_id` (`test_cmd="manual"` is blocked); require Forward/Reverse proof on bugfixes.
6. **Secret & Engine Isolation**: Never read `.env*` secrets or internal harness paths (`.agents/engine/**`, `bin/sdlc-*`, `.sdlc/**`) from domain roles (enforced by `check-read-and-secrets.py`).
7. **Human Supremacy**: Never self-answer high-risk clarifications, self-approve gates in interactive mode, or auto-apply evolution proposals without human sign-off.
