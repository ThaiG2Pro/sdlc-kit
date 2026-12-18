# SDLC Kit — Antigravity Execution Guard (Complements AGENTS.md)

Follow all canonical invariants in root `AGENTS.md`. In Antigravity sessions, also observe:
1. **Capability-Matched Fast Path (`model_tier: frontier-lean`)**: For `scope=tiny`, `bugfix`, or `hotfix`, prefer Prompt Chaining + Deterministic Gate (`bin/sdlc-test-run`) over spawning 4 sequential subagents.
2. **Anti-Self-Evaluation Bias**: Complete S4 tasks only with a real `bin/sdlc-test-run` HMAC `proof_id` (`test_cmd="manual"` is rejected by the engine); require Forward/Reverse regression proof (`--verify-regression`) on every `bugfix`.
3. **Unattended `/goal` Circuit-Breaker**: Cap `S4-FIX <-> S5` loops at `max_fix_loops: 3` and call `sdlc_manage_lifecycle(action="report_harness_problem", ...)` on environment or tool failures.
