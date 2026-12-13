#!/usr/bin/env python3
"""
Multi-target version-drift & 90-day Unhobbling audit detector (`check-kit-version.py`).
Supports all 5 targets: Antigravity (.agents), Claude (.claude), Codex (.codex), Cursor (.cursor), Kiro (.kiro).
Fail-silent, read-only, always exits 0.
"""

import json
import os
import re
import sys
from datetime import date


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def installed_version():
    hint = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None
    candidates = []
    if hint:
        d = hint if hint.startswith(".") else "." + hint
        candidates.append(os.path.join(d, ".kit-manifest.json"))
    for d in (".agents", ".claude", ".codex", ".cursor", ".kiro"):
        candidates.append(os.path.join(d, ".kit-manifest.json"))
    for c in candidates:
        m = read_json(c)
        if isinstance(m, dict) and m.get("kitVersion"):
            return m["kitVersion"], c
    return None, None


def available_version():
    env_v = (os.environ.get("KIRO_SDLC_KIT_VERSION") or os.environ.get("SDLC_KIT_VERSION") or "").strip()
    if env_v:
        return env_v
    home = (os.environ.get("KIRO_SDLC_KIT_HOME") or os.environ.get("SDLC_KIT_HOME") or "").strip()
    if home:
        pkg = read_json(os.path.join(home, "package.json"))
        if isinstance(pkg, dict) and pkg.get("version"):
            return str(pkg["version"]).strip()
    return None


def check_unhobble_due():
    manifest = os.path.join(".harness", "manifest.yaml")
    if not os.path.isfile(manifest):
        return
    try:
        with open(manifest, "r", encoding="utf-8") as fh:
            txt = fh.read()
        m = re.search(r"^next_scheduled_audit:\s*[\"']?(\d{4}-\d{2}-\d{2})[\"']?", txt, flags=re.MULTILINE)
        if m and date.today().isoformat() > m.group(1):
            sys.stderr.write(
                f"⚠ SDLC Unhobbling audit due ({m.group(1)}): run `bin/sdlc-unhobble --check` to prune obsolete scaffolding.\n"
            )
    except OSError:
        pass


def main():
    check_unhobble_due()
    installed, src = installed_version()
    if not installed:
        return 0
    avail = available_version()
    if not avail:
        return 0
    if avail != installed:
        sys.stderr.write(
            f"⚠ SDLC kit drift: installed {installed} ({src}) but {avail} is available — "
            f"re-run `npx sdlc-init . --force` and reload the session.\n"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
