---
name: nextjs-figma-visual-qa
description: >-
  Verifies implemented Next.js/Vuexy UI screens against original Figma screenshots and
  UI specs (`docs/extra-docs/<ticket>/ui/*.md`), reporting concrete PASS/FAIL visual and
  state discrepancies during S5 QA. Use during S5 QA after frontend build completes.
  Do NOT trigger for backend API QA, S1-S3 planning, or S4 code authoring.
license: Apache-2.0
metadata:
  schema_version: "3.0"
  stack: "nextjs"
---

# Next.js Figma Visual QA Checklist (S5)

## 1. Visual & State Triangulation
1. Pull the original Figma screenshot (`get_screenshot`) and compare against the running local screen (desktop + mobile breakpoints).
2. Verify all 4 interactive states: `default`, `loading` (skeleton/spinner), `empty`, and `error` (validation + API failure).
3. Inspect typography, spacing hierarchy, icon names (`tabler-*`), and light/dark theme token contrast.

## 2. Defect Reporting
- File every genuine visual or state mismatch via `sdlc_audit_and_verify(action="report_bug", rca_phase="S4", ...)` with exact viewport, expected Figma element, and observed screenshot/DOM behavior.

## Gotchas
- Never edit frontend `.tsx` files from the QA role; route visual defects back to `developer` (`S4-FIX`).
- Check responsive overflow at `375px` width — fixed pixel widths frequently break mobile tables.
## 3. Canonical Pattern (DON'T vs DO)
**DON'T (vague visual sign-off):**
```text
Checked the page on desktop, looks mostly like Figma. Verdict: GO.
```
**DO (viewport + 4-state binary PASS/FAIL triangulation):**
```text
- Desktop 1440px: default=PASS, loading=PASS, empty=PASS, error=PASS.
- Mobile 375px: FAIL — OrderTable overflows horizontally by 48px (fixed width: 620px) -> filed BUG-002 (HIGH, rca_phase=S4).
```

## Falsifiable Definition of Done
1. Both desktop (`1440px`) and mobile (`375px`) viewports are checked across all 4 states (`default`, `loading`, `empty`, `error`) against the Figma screenshot.
2. Zero product `.tsx` files were edited by QA and every mismatch is filed via `sdlc_audit_and_verify(action="report_bug")`.
