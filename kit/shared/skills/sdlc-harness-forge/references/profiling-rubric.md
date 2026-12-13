# Phase 1 — SkillAlign 6-Axis Profiling Rubric

## 1. Score Capability Gaps (1 = No Gap, 5 = Primary Bottleneck)
| Axis | Diagnostic Question |
|---|---|
| **Goal Modeling** | Does the agent misinterpret business rules, scope, or domain definitions? |
| **State Modeling** | Does the agent lose track of multi-step state, DB schemas, or cross-file contracts? |
| **Planning** | Does the agent jump straight to code without sequencing dependencies? |
| **Execution** | Does the agent fail on fragile CLI commands, version-specific APIs, or formatting? |
| **Verification** | Does the agent stop early, write hollow tests, or rubber-stamp its own output? |
| **Adaptation** | Does the agent loop on repeated errors instead of pivoting or escalating? |

## 2. Degrees of Freedom per Step
- **Low Freedom** (DB migrations, billing, auth, schema validation): Lock via deterministic `scripts/` + `PreToolUse`/`Stop` hooks.
- **Medium Freedom** (code review, API endpoints, test suites): Provide concise templates + `references/` examples.
- **High Freedom** (architecture exploration, UI composition): Provide high-altitude principles and anti-patterns only.

## 3. Capability-Matched Weight & Topology
- **`frontier-lean` (Default)**: Prefer Prompt Chaining + Deterministic Gates; avoid unnecessary multi-subagent handoffs on small/medium tasks (Freehand `arXiv:2612.02442`).
- **`mid-tier-structured`**: Use explicit role isolation, structured checklists, and concrete tool examples.
