# SDLC Kit v3.0 — Scientific Multi-Target Agent Harness

A **project-agnostic, multi-target** SDLC Agent Harness for **Google Antigravity (`agy`)**, **Claude Code (`claude`)**, **OpenAI Codex (`codex`)**, **Cursor (`cursor`)**, and **Kiro (`kiro`)**, backed by a zero-dependency **SQLite Context Engine** (8 Chunky MCP tools, ~1.5ms) and **Canonical Harness IR** (`AGENTS.md` + `.harness/`).

> 📖 **Installing & daily workflow?** See **[GUIDE.md](GUIDE.md)**. **Full v3.0 scientific architecture & provenance plan?** See **[docs/harness-upgrade-plan.md](docs/harness-upgrade-plan.md)**.

---

## Architecture Overview

```mermaid
flowchart TB
    subgraph SRC["1. Canonical Harness IR (Single Source of Truth)"]
        direction LR
        IR["kit/canonical/ & kit/shared/\nAGENTS.md · agents.json · Skills · Hooks · Engine"]
        COMP["bin/init.mjs\nMulti-Target Compiler"]
        TARGETS["5 Target Runtimes\nAntigravity · Claude · Codex · Cursor · Kiro"]
        IR --> COMP --> TARGETS
    end

    subgraph ORCH["2. Capability-Matched SDLC Pipeline (model_tier: frontier-lean)"]
        direction LR
        O["Orchestrator\nsdlc-full · sdlc-fast"]
        S12["S1-S2 Analyst\nSpec & Edge Cases"]
        S3["S3 Architect\nADRs · Tasks · Sprint Contract"]
        S4["S4 Developer\nCode · Tests · S4-FIX"]
        S5["S5 QA Evaluator\nTriangulation · Legality"]
        S6["S6 Release\nArchive & Retro"]

        O -->|"Full 4-Role (High-Risk / full)"| S12
        S12 -->|"SPEC_LOCK + Handoff"| S3
        S3 -->|"DESIGN_REVIEW + Handoff"| S4
        O -.->|"Lean 2-Agent / Fast-Track"| S4
        S4 -->|"BUILD + HMAC Proof"| S5
        S5 -->|"NO-GO (Fresh S4-FIX, max 3)"| S4
        S5 -->|"GO (QA Gate)"| S6
    end

    subgraph GUARD["3. Deterministic Computational Guards (Fail-Closed)"]
        direction LR
        H_START["SessionStart\nStatus · Memory · Reading Order"]
        H_PRE["PreToolUse\nWrite-Fence · Shell · Secret Guard"]
        H_POST["PostToolUse & Stop\nFast-Lint · Loop-Limit Breaker"]
        PROOF["bin/sdlc-test-run\nHMAC Proof · Red/Green · Legality"]
    end

    subgraph ENGINE["4. Zero-Dependency SQLite Context Engine (~1.5ms)"]
        direction LR
        MCP["8 Chunky MCP Tools (bin/sdlc-mcp)\nConcise Defaults · Atomic Bundles"]
        DB[(".sdlc/branches/{branch}.db\nState · Specs · Task Graph · Handoff\nSprint Contract · Proofs · FTS5")]
        OBS["Loop-2 Observability\nOTel Traces · 4-Layer Memory · Dreaming"]
        MCP <--> DB
        DB <--> OBS
    end

    TARGETS --> ORCH
    ORCH <--> GUARD
    ORCH <--> MCP
    PROOF --> DB

    classDef src fill:#1e293b,stroke:#64748b,color:#f8fafc
    classDef orch fill:#0f172a,stroke:#38bdf8,color:#f8fafc
    classDef guard fill:#3b1d2e,stroke:#f43f5e,color:#fff1f2
    classDef engine fill:#064e3b,stroke:#10b981,color:#ecfdf5

    class IR,COMP,TARGETS src
    class O,S12,S3,S4,S5,S6 orch
    class H_START,H_PRE,H_POST,PROOF guard
    class MCP,DB,OBS engine
```

---

## Quickstart (3 Steps)

**Prerequisites**: **Node >= 18** + **Python 3** (zero npm/pip dependencies). Works natively on **macOS / Linux**, and on **Windows** via **WSL** (recommended) or **Git Bash**.

### 1. Install into your project (no `git clone` needed)

```bash
cd /path/to/my-project

# Install for your IDE (agy | claude | codex | cursor | kiro | all)
npx github:ThaiG2Pro/sdlc-kit --target agy --yes

# Or install for all 5 platforms at once
npx github:ThaiG2Pro/sdlc-kit --target all --title "My App" --yes

# Verify installed targets, hooks, AGENTS.md budget, and SQLite FTS5
./bin/sdlc-doctor
```

> **Upgrading an existing install?** Add `--force` (or preview changes first with `--check`):
> ```bash
> npx github:ThaiG2Pro/sdlc-kit --target agy --force --yes
> ```

### 2. Onboard your codebase (once per repo)

```bash
# Probe real build/test/lint commands & git hotspots
./bin/sdlc-forensics --repo .

# Optional: apply a stack preset (fastapi | laravel | nestjs | nextjs)
node .agents/tools/apply-stack.mjs nextjs
```

Then open your IDE and run **`onboarder`** (e.g. `/agents onboarder` on Antigravity, `/onboarder` on Claude) so it writes lean `context/*.md` files and indexes them into SQLite FTS5.

### 3. Run a Feature or Bugfix

- **New Feature / CR / Rebuild (S1 → S6)**: Invoke **`sdlc-full`** (runs Lean 2-Agent mode for low-risk `rigor=lite` tasks, or full 4-role `analyst → architect → developer → qa` isolation for high-risk/full work).
- **Bugfix / Hotfix (S4 → S6)**: Invoke **`sdlc-fast`** (enforces Red-before-Green regression proof via `bin/sdlc-test-run --verify-regression`).
- **Step-by-step interactive mode**: Switch directly between `/agents analyst`, `/agents architect`, `/agents developer`, `/agents qa`.

---

## Multi-Platform Compiler (Canonical IR -> 5 Targets)

One source (`kit/canonical/` + `kit/shared/`) compiles synchronously to 5 runtimes with zero duplicated agent prose:

| Target | Emits | Native Guardrails & Features |
|---|---|---|
| **Antigravity (`agy`)** | `.agents/` + `GEMINI.md` + `AGENTS.md` | 5 lifecycle hooks (`SessionStart`, `PreToolUse` shell/write/read-secrets, `PostToolUse` fast-lint, `Stop` loop-limit) + `/run-workflow` template |
| **Claude Code (`claude`)** | `.claude/` (`CLAUDE.md` -> `@../AGENTS.md`) | `agent_type`-keyed hooks, `sandbox.allowUnsandboxedCommands=false`, `.env*`/`.harness/**` deny list |
| **OpenAI Codex (`codex`)** | `.codex/` + `AGENTS.md` + `agents/openai.yaml` | `codex_hooks = true`, `sandbox_mode = "workspace-write"`, `allow_implicit_invocation: false` on side-effecting skills |
| **Cursor (`cursor`)** | `.cursor/` + `AGENTS.md` | camelCase `hooks.json` (`failClosed: true`, `loop_limit: 5`) + file-scoped `.cursor/rules/sdlc-code-guard.mdc` |
| **Kiro (`kiro`)** | `.kiro/` + `AGENTS.md` | Per-agent JSON write-fence + `context-map.mjs` wiring |

---

## Key Capabilities (v3.0)

1. **Zero-Dependency SQLite Context Engine (`bin/sdlc-mcp`)**: 8 chunky MCP tools (~1.5ms, `concise` defaults, atomic & idempotent bundles, branch-isolated `.sdlc/branches/{branch}.db`) + structured `phase_handoff` (`reading_order` & `file_summaries`) to eliminate cross-agent duplicate reads.
2. **Code-Over-Docs Precedence**: Live source code always overrides stale docs (`AGENTS.md` kept `<=100` lines, `<30 KiB`), enforced with `./bin/sdlc-doc-garden`.
3. **Capability-Matched Routing (`model_tier: frontier-lean` default)**: Avoids unnecessary 4-subagent overhead on tiny/bugfix/low-risk features while preserving strict 4-role isolation for Auth/Billing/DB Schema/Public API or `rigor=full`.
4. **Cryptographic Test Proofs (`bin/sdlc-test-run`)**: Rejects `test_cmd="manual"` or unverified completions; records HMAC-signed `proof_id` (`PRF-...`) in SQLite, compresses green output to 2 lines, verifies Red-before-Green (`--verify-regression`) on bugfixes, and scans for hollow tests via `check_test_legality.py`.
5. **Fail-Closed Guards & Security**: `PreToolUse` hooks block `.env*`/credential reads and enforce role write-fences; `./bin/sdlc-skillscan` scans skills and external intake tickets for prompt injection.
6. **Observability, 4-Layer Memory & Self-Evolution**: PII-scrubbed OTel traces in `.sdlc/traces/`, `report_harness_problem` circuit-breaker (`max_fix_loops: 3`), `./bin/sdlc-ctx memory dream`, human-gated `./bin/sdlc-ctx evolve analyze`, and `./bin/sdlc-unhobble --check` 90-day pruning audit.

---

## For Kit Contributors (Testing `sdlc-kit` Itself)

Run these commands inside the `sdlc-kit` repository (not inside a target project):

```bash
npm test                                                # 59 SQLite Context Engine & v3 harness unit tests
./bin/sdlc-doctor                                       # Structural health check
./bin/sdlc-doc-garden                                   # Stale-doc & budget audit
./bin/sdlc-skillscan                                    # Hybrid static + semantic security scan
python3 .harness/evals/validate_skills_ref.py           # agentskills.io compliance (26 skills)
python3 .harness/evals/run_trigger_eval.py              # 24-query trigger precision/recall
python3 .harness/evals/run_paired_eval.py               # Paired With/Without k=4 sandbox eval
./bin/sdlc-unhobble --check                             # 90-day / model-upgrade pruning audit
```
