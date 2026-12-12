---
name: sprint-retro
description: Optional 2-minute post-S6 retrospective — capture only genuinely reusable cross-change lessons into Context Engine role memory.
---

# Sprint Retro (Optional Post-S6)

Run after S6 only if something genuinely reusable surfaced (a recurring bug pattern, spec ambiguity trap, or architecture gotcha). Skip on clean, routine changes — never invent filler.

1. Review `gate_history`, `qa_bugs`, and `dev_deviations` for the completed change via `sdlc_inspect_query`.
2. Distill at most **3 one-line lessons** (what broke, why, how to prevent next time).
3. Persist reusable lessons into Context Engine (`bin/sdlc-ctx role remember --role <role> --lesson "..."`) so future changes benefit automatically.
