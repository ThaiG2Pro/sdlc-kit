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

## Quickstart

```bash
cd /path/to/my-project

# Install for all 5 platforms (or pick: agy | claude | codex | cursor | kiro)
node /path/to/sdlc-kit/bin/init.mjs . --target all --title "My App" --yes

# Verify all installed targets, hooks, AGENTS.md budget, and SQLite FTS5
./bin/sdlc-doctor
```

Zero external pip dependencies (100% Python 3 standard library + Node >= 18).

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

## Key v3.0 Scientific Harness Capabilities

1. **Code-Over-Docs Precedence (Xu & Wu Rule)**: Embedded directly in root `AGENTS.md` (`<=100` lines, `<30 KiB`) + `bin/sdlc-doc-garden` CI drift checks.
2. **8 Chunky MCP Tools (`bin/sdlc-mcp`)**: `sdlc_manage_lifecycle`, `sdlc_record_spec_bundle`, `sdlc_record_design_bundle`, `sdlc_get_work_context`, `sdlc_submit_task_result`, `sdlc_audit_and_verify`, `sdlc_flex_patch`, `sdlc_inspect_query` — deterministic `sort_keys=True` JSON + stripped volatile timestamps for KV-Cache stability.
3. **Capability-Matched Harnessing (`model_tier: frontier-lean` default)**: Streamlined Prompt Chaining + Deterministic Gate for `scope=tiny` / `bugfix` / `hotfix` on frontier models; switchable to `mid-tier-structured` in `sdlc.config.json`.
4. **Anti-Self-Evaluation Bias & Forward/Reverse Proofs (`bin/sdlc-test-run`)**: Rejects `test_cmd="manual"` or forged completions; records HMAC-signed `proof_id` (`PRF-...`) in SQLite, compresses PASS output to 2 lines (Reversible Compaction), and verifies Red-before-Green (`--verify-regression`) on bugfixes + `check_test_legality.py` AST/regex hollow-test detection.
5. **SkillAlchemy Forensics, 4-Layer Memory & Security**: `bin/sdlc-forensics` (live command probe + git hotspots + workspace-only `>=2` time-slice traces), `bin/sdlc-ctx memory dream` (4-layer consolidation + stale pruning), `bin/sdlc-skillscan` (static + semantic prompt-injection scan including `--scan-intake`), and `sdlc-harness-forge` meta-skill.
6. **OTel Raw Execution Traces, Closed-Loop Evolution & Unhobbling**: Automatic PII-scrubbed OTel spans in `.sdlc/traces/`, `report_harness_problem` circuit-breaker (`max_fix_loops: 3`), human-gated `bin/sdlc-ctx evolve analyze`, `.harness/evals/` (`skills-ref`, 24-query trigger eval, paired `pass^4` eval), and `bin/sdlc-unhobble --check` 90-day pruning audit.

---

## Verification

```bash
npm test                                                # 59 SQLite Context Engine & v3 harness unit tests
./bin/sdlc-doctor                                       # 5-target structural health check
./bin/sdlc-doc-garden                                   # Stale-doc & budget audit
./bin/sdlc-skillscan                                    # Hybrid static + semantic security scan
python3 .harness/evals/validate_skills_ref.py           # agentskills.io compliance
python3 .harness/evals/run_trigger_eval.py              # 24-query trigger precision/recall
python3 .harness/evals/run_paired_eval.py               # Paired With/Without k=4 sandbox eval
./bin/sdlc-unhobble --check                             # 90-day / model-upgrade pruning audit
```
