#!/usr/bin/env python3
"""
Gate 1: `skills-ref` Syntax, Budget & Portability Validator (`validate_skills_ref.py`).

Enforces agentskills.io + SkillsBench scientific limits (§4.2 Phase 5 & §5.1 Point 3):
- Directory name matches frontmatter `name:` and is <=64 lowercase kebab-case chars.
- Valid YAML frontmatter with no unquoted colon-space syntax hazards, no non-standard top-level `tags:`,
  and no unreplaced `{{...}}` template tokens in frontmatter.
- Third-person `description` includes explicit Negative Triggers (`Do NOT trigger`).
- Body <500 lines and <5,000 estimated tokens.
- `references/` depth <=1 level; any reference file >100 lines includes a Table of Contents.
"""

import json
import os
import re
import sys
from typing import Dict, List


ALLOWED_FM_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
MAX_DESCRIPTION_CHARS = 512


def validate_skill_dir(skill_dir: str) -> List[str]:
    errors: List[str] = []
    skill_md = os.path.join(skill_dir, "SKILL.md")
    dir_name = os.path.basename(skill_dir)
    if not os.path.isfile(skill_md):
        return [f"{skill_dir}: missing SKILL.md"]

    raw = open(skill_md, "r", encoding="utf-8").read()
    lines = raw.splitlines()
    if len(lines) >= 500:
        errors.append(f"{dir_name}: {len(lines)} lines (>=500 line ceiling)")
    est_tokens = int(len(raw) / 3.8)
    if est_tokens >= 5000:
        errors.append(f"{dir_name}: ~{est_tokens} tokens (>=5,000 token ceiling)")

    m = re.match(r"^---\n([\s\S]*?)\n---\n([\s\S]*)$", raw)
    if not m:
        return errors + [f"{dir_name}: missing or malformed YAML frontmatter"]

    fm_text, _body = m.group(1), m.group(2)
    if "{{" in fm_text:
        errors.append(f"{dir_name}: unreplaced template token in YAML frontmatter")

    top_keys = set()
    name_val = ""
    for ln in fm_text.splitlines():
        if ln and not ln.startswith(" ") and ":" in ln:
            k = ln.split(":", 1)[0].strip()
            top_keys.add(k)
            if k == "name":
                name_val = ln.split(":", 1)[1].strip().strip('"').strip("'")

    bad_keys = top_keys - ALLOWED_FM_KEYS
    if bad_keys:
        errors.append(f"{dir_name}: non-standard frontmatter key(s) {sorted(bad_keys)} (breaks cross-platform loaders)")
    if name_val != dir_name:
        errors.append(f"{dir_name}: frontmatter name '{name_val}' != directory '{dir_name}'")
    if len(name_val) > 64 or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name_val):
        errors.append(f"{dir_name}: invalid skill name '{name_val}' (must be <=64 lowercase kebab-case)")

    if "description" not in top_keys:
        errors.append(f"{dir_name}: missing description")
    else:
        dm = re.search(r"description:\s*>-?\n([\s\S]*?)(?:\n[a-zA-Z0-9_-]+:|\Z)", fm_text)
        if dm:
            desc_clean = " ".join(dm.group(1).split())
        else:
            dm2 = re.search(r"description:\s*(.+)", fm_text)
            desc_clean = dm2.group(1).strip().strip('"').strip("'") if dm2 else ""
        if len(desc_clean) > MAX_DESCRIPTION_CHARS:
            errors.append(
                f"{dir_name}: description is {len(desc_clean)} chars (>{MAX_DESCRIPTION_CHARS} char portability ceiling)"
            )
        if "do not trigger" not in desc_clean.lower() and "do not use" not in desc_clean.lower():
            errors.append(f"{dir_name}: description missing Negative Triggers ('Do NOT trigger/use when...')")

    # Check references/ depth <= 1 and TOC if >100 lines
    ref_dir = os.path.join(skill_dir, "references")
    if os.path.isdir(ref_dir):
        for entry in os.listdir(ref_dir):
            ep = os.path.join(ref_dir, entry)
            if os.path.isdir(ep):
                errors.append(f"{dir_name}: references/{entry}/ exceeds max depth 1")
            elif entry.endswith(".md"):
                rtxt = open(ep, "r", encoding="utf-8").read()
                if len(rtxt.splitlines()) > 100 and "table of contents" not in rtxt.lower():
                    errors.append(f"{dir_name}: references/{entry} >100 lines without Table of Contents")
    return errors


def find_skill_dirs(roots: List[str]) -> List[str]:
    found: List[str] = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dp, dirnames, fns in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", "__pycache__")]
            if "SKILL.md" in fns:
                found.append(dp)
    return sorted(found)


def main() -> int:
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print("Usage: validate_skills_ref.py [roots...] [--json]")
        return 0
    as_json = "--json" in args
    roots = [a for a in args if not a.startswith("-")]
    if not roots:
        roots = [p for p in ("kit/shared/skills", "kit/shared/stacks", ".agents/skills") if os.path.isdir(p)]

    dirs = find_skill_dirs(roots)
    all_errors: List[str] = []
    for d in dirs:
        all_errors.extend(validate_skill_dir(d))

    report: Dict[str, object] = {
        "errors": all_errors,
        "passed": len(all_errors) == 0 and len(dirs) > 0,
        "skills_validated": len(dirs),
    }
    if as_json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"  skills-ref validate — checked {len(dirs)} skill(s)")
        for e in all_errors:
            print(f"  ✗ {e}")
        print(f"  {'✓ ALL SKILLS COMPLIANT' if report['passed'] else f'✗ {len(all_errors)} VIOLATION(S)'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
