# {{PROJECT_TITLE}} — SDLC Kit (Antigravity)

Lean, high-velocity SDLC harness backed by the **SQLite Context Engine** (MCP `sdlc_*` tools, ~1.5ms; CLI fallback `bin/sdlc-ctx`).

## 1. Execution Modes
- **Interactive (Default & Preferred)**: Switch directly to `/agents <role>` (`analyst`, `architect`, `developer`, `qa`, `onboarder`, `intake`, `context-refresh`) to collaborate in real time.
- **Orchestrated**: Use `sdlc-full` (feature/cr/rebuild: S1→S6) or `sdlc-fast` (bugfix/hotfix: S4→S5→S6). Only spawn subagents (`invoke_subagent`) when the user explicitly requests autonomous batch execution.

## 2. Core Invariants
1. **Only `developer` writes product code** (`src/**`, `app/**`, `lib/**`). All other roles are read-only on product source.
2. **Context Engine = Single Source of Truth**: Read/write state, specs, ADRs, tasks, and QA via MCP `sdlc_*` tools. Do not maintain legacy markdown baton files (`_handoff.md`, `_state.json`, `_decisions.jsonl`).
3. **Engine Isolation**: Domain roles never read `.agents/engine/**`, `bin/**`, `.agents/tools/**`, or SQLite metadata (`PRAGMA`, `sqlite_master`).
4. **Human Supremacy**: Never self-answer clarifications or self-approve gates in interactive mode.

## 3. MCP Tools (7 Chunky Tools)
1. `sdlc_manage_lifecycle` — init, status, list, transition (`S1`–`S6`), `gate_inspect`, `gate_pass`.
2. `sdlc_record_spec_bundle` — batch insert ACs, edge cases, clarifications, STRIDE threats, `commit_spec_lock`.
3. `sdlc_get_work_context` — active task + mapped ACs + ADRs + schemas in 1 call.
4. `sdlc_submit_task_result` — `start`, `complete` (with `test_cmd` & `exit_code=0`), or `list` tasks.
5. `sdlc_audit_and_verify` — QA audit context, batch test scenarios/runs, bug reports, GO/NO_GO verdict.
6. `sdlc_flex_patch` — in-flight hot-patches (`patch_req`, `supersede_adr`, `split_task`, `preview_impact`, `qa_mark_known_issue`).
7. `sdlc_inspect_query` — FTS5 search (`search_knowledge`, `search_decisions`), table inspect, `safe_sql`.

## 4. Surgical Context Reads (by Role)
| File | Analyst | Architect | Developer | QA |
|---|:-:|:-:|:-:|:-:|
| `context/project.md` + `glossary.md` | ✓ | – | – | – |
| `context/stack.md` + `conventions.md` | – | ✓ | ✓ | ✓ |
| `context/architecture.md` | – | ✓ | ✓ | – |
| `.agents/steering/security.md` | ✓ | ✓ | – | – |
