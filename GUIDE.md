# SDLC Kit v3.0 — User Guide

Step-by-step guide to installing, onboarding, running S1→S6 pipelines, verifying tests with HMAC proofs, and maintaining `sdlc-kit` v3.0.

---

## 1. Install Into Any Project

```bash
cd /path/to/my-project

# Single target (agy | claude | codex | cursor | kiro)
npx github:ThaiG2Pro/sdlc-kit --target agy --yes

# All 5 platforms (Antigravity, Claude Code, OpenAI Codex, Cursor, Kiro)
npx github:ThaiG2Pro/sdlc-kit --target all --title "My App" --yes

# Upgrade an existing install
npx github:ThaiG2Pro/sdlc-kit --target agy,claude,cursor --force --yes

# Dry-run preview before upgrading
npx github:ThaiG2Pro/sdlc-kit --target all --check
```

`init.mjs` scaffolds:
- Root `AGENTS.md` (`<=100` lines), `.harness/` (`manifest.yaml`, `sandbox/policy.json`, `observability/error-taxonomy.json`, `evals/`), `sdlc.config.json` (default `model_tier: "frontier-lean"`), `pipelines.json`, `context/`, `docs/`.
- Selected target folders (`.agents/`, `.claude/`, `.codex/`, `.cursor/`, `.kiro/`) compiled from a single canonical agent catalog (`kit/canonical/agents.json`).
- Executables in `./bin/`: `sdlc-ctx`, `sdlc-mcp`, `sdlc-setup`, `sdlc-demo`, `sdlc-test-run`, `sdlc-doctor`, `sdlc-forensics`, `sdlc-doc-garden`, `sdlc-skillscan`, `sdlc-unhobble`.
- Automatically prunes legacy Baton v1 tools (`pipeline-guard.mjs`, `cpp-guard.mjs`, `state-set.mjs`, `state-schema.mjs`, `baton-compact.mjs`) on `--force`.

---

## 2. Onboard Your Project (SkillAlchemy Evidence Pipeline)

1. Run local forensics first to probe live commands and git fix hotspots:
   ```bash
   ./bin/sdlc-forensics --repo .
   ```
2. Optionally apply a lean stack preset (`<=3` focused skills per stack: `fastapi`, `laravel`, `nestjs`, `nextjs`):
   ```bash
   node .agents/tools/apply-stack.mjs fastapi
   ```
3. Run the `onboarder` role (`/agents onboarder` on Antigravity or `/onboarder` on Claude) to populate lean `<=80`-line `context/*.md` files and index them into SQLite FTS5.
4. Verify health & docs:
   ```bash
   ./bin/sdlc-doctor
   ./bin/sdlc-doc-garden
   ```

---

## 3. Run a Work Item (S1 → S6)

- **Full flows (`feature` · `cr` · `rebuild`)**: Use `sdlc-full` or step directly through `/agents analyst` (S1–S2 `SPEC_LOCK`) -> `/agents architect` (S3 `sdlc_record_design_bundle` + `DESIGN_REVIEW`) -> `/agents developer` (S4 `BUILD`) -> `/agents qa` (S5 `QA`) -> `/agents developer` (S6 `RELEASE`).
- **Fast-track (`bugfix` · `hotfix`)**: Use `sdlc-fast`.
- **Deterministic Test Proof (S4)**:
  ```bash
  ./bin/sdlc-test-run --change "<id>" --task "T1" --failfast -- pytest tests/
  ```
- **Forward/Reverse Regression Proof (`bugfix` / `S4-FIX`)**:
  ```bash
  ./bin/sdlc-test-run --verify-regression --change "<id>" --bug "BUG-01" --code-paths "src/auth.py" -- pytest tests/test_auth.py
  ```
- **Hollow-Test Legality Check (S5 QA)**:
  ```bash
  python3 .agents/skills/qa-verify/scripts/check_test_legality.py --paths tests/test_auth.py
  ```

---

## 4. Maintain, Evolve & Prune (Phase 6)

- **Raw-Trace Evolution Proposal (Human-Gated)**:
  ```bash
  ./bin/sdlc-ctx evolve analyze --change "<id>" --feedback "short friction note"
  ```
- **4-Layer Memory Dreaming**:
  ```bash
  ./bin/sdlc-ctx memory dream
  ```
- **Security Scan (Skills & Untrusted Intake Docs)**:
  ```bash
  ./bin/sdlc-skillscan
  ./bin/sdlc-skillscan --scan-intake docs/extra-docs/
  ```
- **90-Day / Model-Upgrade Unhobbling Audit**:
  ```bash
  ./bin/sdlc-unhobble --check
  ```
