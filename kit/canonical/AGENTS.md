# {{PROJECT_TITLE}} — SDLC Kit v3.0 (Canonical Root Map)

Scientific, multi-target SDLC harness backed by the **SQLite Context Engine** (8 Chunky MCP `sdlc_*` tools, ~1.5ms; CLI `bin/sdlc-ctx`). Default `model_tier: frontier-lean`.

## 1. Non-Negotiable Invariants
1. **Code-Over-Docs Precedence (Xu & Wu Rule)**: When `context/*.md`, `docs/`, or architecture prose contradicts the live codebase/configs, **follow the existing source code** and report the discrepancy in your final response (or run `context-refresh`) — *except* blocks explicitly marked `[MIGRATION_TARGET]` during `rebuild`/`tech-debt`.
2. **Role Write-Fence & Secret Isolation**: Only `developer` writes product code (`src/**`, `app/**`, `lib/**`). Reading `.env*` secrets or internal harness paths (`.agents/engine/**`, `bin/sdlc-*`, `.sdlc/**`) by domain roles is blocked deterministically by `PreToolUse` hooks.
3. **Context Engine = Single Source of Truth**: State, specs, Sprint Contracts, HMAC test proofs, and 4-layer memory live in SQLite (`.sdlc/branches/<branch>.db`). Do not create legacy Markdown baton files (`_state.json`, `_handoff.md`, `memory/*.md`).
4. **Human Supremacy**: Never self-answer high-risk clarifications, never self-approve gates in interactive mode, and never auto-apply evolution proposals without human review.

## 2. Compressed Skill Index (100% Deterministic Routing)
| Phase / Task | Canonical Skill Path | Role |
|---|---|---|
| Orchestration / Gates / Routing | `.agents/skills/sdlc-orchestration-core/SKILL.md` | `sdlc-full`, `sdlc-fast` |
| S1 Intake + S2 Spec Lock | `.agents/skills/spec-craft/SKILL.md` | `analyst` |
| S3 Design + Sprint Contract | `.agents/skills/design-audit/SKILL.md` | `architect` |
| S4 Build / S4-FIX / S6 Release | `.agents/skills/build-verify/SKILL.md` | `developer` |
| S5 Independent QA + Legality | `.agents/skills/qa-verify/SKILL.md` | `qa` |
| Post-S6 Trace Retro + Dreaming | `.agents/skills/sprint-retro/SKILL.md` | `orchestrator` |
| New Stack / Domain Harness | `.agents/skills/sdlc-harness-forge/SKILL.md` | `architect` / engineer |

## 3. Verified Harness Commands
- **Tests + HMAC Proof (2-line PASS)**: `bin/sdlc-test-run --change "<id>" --task "<T>" --failfast -- <test_cmd>`
- **Bugfix Forward/Reverse Proof**: `bin/sdlc-test-run --verify-regression --change "<id>" --bug "<B>" --code-paths "<files>" -- <test_cmd>`
- **Loop-2 Retro Dashboard (User Trigger)**: `bin/sdlc-ctx retro status`
- **Health / Security / Forensics / Pruning**: `bin/sdlc-doctor` · `bin/sdlc-skillscan` · `bin/sdlc-forensics` · `bin/sdlc-doc-garden` · `bin/sdlc-unhobble --triage`

## 4. 8 Chunky MCP Tools
`sdlc_manage_lifecycle` · `sdlc_record_spec_bundle` · `sdlc_record_design_bundle` · `sdlc_get_work_context` · `sdlc_submit_task_result` · `sdlc_audit_and_verify` · `sdlc_flex_patch` · `sdlc_inspect_query`

## 5. Surgical Context Reads (by Role)
| File | Analyst | Architect | Developer | QA |
|---|:-:|:-:|:-:|:-:|
| `context/project.md` + `glossary.md` | ✓ | – | – | – |
| `context/stack.md` + `conventions.md` | – | ✓ | ✓ | ✓ |
| `context/architecture.md` | – | ✓ | ✓ | – |
| `{{PLATFORM_DIR}}/steering/security.md` | ✓ | ✓ | – | – |
