---
name: spec-craft
description: Fast, high-signal S1/S2 specification playbook — risk-tiered assumptions, max-5 clarifications, concrete edge cases, conditional STRIDE, Intent Mirroring, and SPEC_LOCK audit.
---

# Spec Craft (S1 Intake + S2 Spec Lock)

## 1. Risk-Tiered Analysis (Zero-Guess vs Fast Defaults)
- **High-Risk (Zero-Guess)**: Auth/RBAC, Billing/Money, DB Schema, Public API contracts, Data Loss. Never guess — surface as `[UNCLEAR]` and ask the user directly.
- **Low-Risk (Sensible Defaults)**: Internal naming, UI spacing, minor wording. Pick clean conventions, tag `[ASSUMED]`, and keep moving.
- **Ban boilerplate**: Never list generic infra noise ("network drops", "server crashes"). Every assumption/risk must target a concrete domain entity, state transition, or permission.

## 2. Clarification Budget (Max 5)
- Ask at most **5 high-impact questions**, prioritized by: Scope > Data Integrity > Business Rules > UX.
- Always propose a recommended default option for each question.
- In interactive mode, **stop and ask the user in chat** before locking specs. Never self-answer into SQLite.

## 3. Testable ACs & Edge Cases
- Record via `sdlc_record_spec_bundle(action="add_requirements", ...)`:
  - Format: `AC-{NNN}` (or `AC-{ticket}-{NNN}`), tag ∈ `[CONFIRMED | ASSUMED | UNCLEAR | MISSING]`, concrete `GIVEN / WHEN / THEN`.
  - Standard scope: ≥2 happy + ≥2 error paths per user story. Tiny scope (≤3 files, no schema/auth/integration change): ≥1 happy + ≥1 error path. No padding, no `TBD`.
- Record via `sdlc_record_spec_bundle(action="add_edge_cases", ...)`:
  - Cover only relevant categories (input boundary, state transition, concurrency, permission, data integrity). Minimum 3 for tiny, 6 for standard.
- **Conditional STRIDE**: Run ONLY if `sdlc.config.json → security.stride_analysis == "always"` OR feature touches Auth / Payment / PII / External Input. Record concrete threats via `add_threat`.

## 4. SPEC_LOCK Readiness (Intent Mirroring)
Before passing `SPEC_LOCK`, verify via `sdlc_manage_lifecycle(action="gate_inspect", gate_name="SPEC_LOCK")` and present:
1. **In-Scope ACs** & **Explicit Out-of-Scope**
2. **Disambiguated domain terms** (only overloaded terms)
3. **Top 2 Concrete Domain Failure Scenarios** + mitigations
