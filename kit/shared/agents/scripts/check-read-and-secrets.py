#!/usr/bin/env python3
"""
Deterministic PreToolUse Read & Secret Isolation Guard (`check-read-and-secrets.py`).

Enforces two non-negotiable Computational Boundaries outside LLM prose (Controls Matrix §3.2):
1. Secret Protection (ALL actors incl. developer & plain session):
   Blocks reading `.env`, `.env.*` (except `.env.example`, `.env.sample`, `.env.template`, `.env.test`),
   private keys (`*.pem`, `*.key`, `*id_rsa*`, `*id_ed25519*`), and host credential stores
   (`~/.ssh/*`, `~/.aws/credentials`, `~/.npmrc`, `~/.pypirc`).
2. Engine Isolation (Domain roles: analyst, architect, qa, intake, onboarder, context-refresh, sdlc-full, sdlc-fast):
   Blocks reading internal harness/engine code (`.agents/engine/**`, `.claude/engine/**`,
   `.kiro/engine/**`, `bin/sdlc-*`, `.sdlc/**`).

Supports all 5 target hosts: Antigravity (`toolCall`), Claude Code, OpenAI Codex, Cursor, and Kiro.
Self-test: `python3 check-read-and-secrets.py --self-test`
"""

import fnmatch
import json
import os
import sys

_SCRIPT = os.path.abspath(__file__)
_IS_KIT_SOURCE = "/kit/shared/agents/scripts" in _SCRIPT.replace("\\", "/")
_UP = ("..", "..", "..", "..") if _IS_KIT_SOURCE else ("..", "..", "..")
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(_SCRIPT), *_UP))

_SAFE_ENV_NAMES = frozenset({
    ".env.example", ".env.sample", ".env.template", ".env.test", ".env.dist", ".env.schema"
})

_SECRET_BASENAME_GLOBS = (
    "*.pem", "*.key", "*.p12", "*.pfx", "*id_rsa*", "*id_ed25519*", "*id_ecdsa*",
    ".npmrc", ".pypirc", ".netrc",
)

_SECRET_PATH_FRAGMENTS = (
    "/.ssh/", "/.aws/credentials", "/.config/gcloud/", "/.kube/config",
)

_DOMAIN_ISOLATED_ROLES = frozenset({
    "analyst", "architect", "qa", "intake", "onboarder", "context-refresh", "sdlc-full", "sdlc-fast"
})

_ENGINE_INTERNAL_PREFIXES = (
    ".agents/engine/", ".claude/engine/", ".codex/engine/", ".cursor/engine/", ".kiro/engine/",
    ".agents/tools/", ".claude/tools/", ".kiro/tools/",
    "bin/sdlc-", ".sdlc/",
)


def resolve_actor(data: dict, argv=None):
    argv = sys.argv if argv is None else argv
    if len(argv) > 1 and str(argv[1]).strip() and not str(argv[1]).startswith("-"):
        return str(argv[1]).strip()
    for key in ("agent_type", "subagent_type", "agentName", "actor", "role"):
        val = (data.get(key) or "").strip()
        if val:
            return val
    env_role = (os.environ.get("SDLC_ACTIVE_ROLE") or "").strip()
    return env_role or None


def extract_target_path(data: dict) -> str:
    ti = data.get("tool_input") or data.get("toolInput") or {}
    tc_args = (data.get("toolCall") or {}).get("args") or {}
    return (
        ti.get("file_path")
        or ti.get("path")
        or tc_args.get("Path")
        or tc_args.get("file_path")
        or data.get("file_path")
        or data.get("path")
        or ""
    )


def normalize_rel(raw_path: str) -> str:
    if not raw_path:
        return ""
    norm = raw_path.replace("\\", "/")
    expanded = os.path.expanduser(norm)
    if os.path.isabs(expanded):
        root_norm = _PROJECT_ROOT.replace("\\", "/").rstrip("/") + "/"
        if expanded.startswith(root_norm):
            return expanded[len(root_norm):]
        return expanded
    return norm.lstrip("./") if not norm.startswith(".env") and not norm.startswith(".") else (norm[2:] if norm.startswith("./") else norm)


def classify_read(actor, raw_path: str):
    """Return actionable block reason if reading `raw_path` violates Secret or Engine Isolation policy, else None."""
    if not raw_path:
        return None
    full_norm = os.path.expanduser(raw_path).replace("\\", "/")
    base = os.path.basename(full_norm)
    base_lower = base.lower()

    # 1. Universal Secret Protection (applies to every actor)
    if base_lower == ".env" or (base_lower.startswith(".env.") and base_lower not in _SAFE_ENV_NAMES):
        return (
            f"Secret boundary violation — reading '{base}' is prohibited to prevent credential leakage. "
            f"Inspect '.env.example' or variable names in config schemas instead."
        )
    for frag in _SECRET_PATH_FRAGMENTS:
        if frag in full_norm or full_norm.endswith(frag.rstrip("/")):
            return f"Secret boundary violation — reading host credential path '{raw_path}' is prohibited."
    for pat in _SECRET_BASENAME_GLOBS:
        if fnmatch.fnmatch(base_lower, pat):
            return f"Secret boundary violation — reading private key/credential file '{base}' is prohibited."

    # 2. Engine Isolation for domain roles
    rel = normalize_rel(raw_path)
    if actor in _DOMAIN_ISOLATED_ROLES:
        for pref in _ENGINE_INTERNAL_PREFIXES:
            if rel.startswith(pref) or rel == pref.rstrip("/"):
                return (
                    f"Engine Isolation invariant — role '{actor}' may not inspect internal harness path '{rel}'. "
                    f"Use the MCP `sdlc_*` tools as your sole Context Engine interface."
                )
    return None


def _emit_span_safe(actor, raw_path, reason):
    try:
        for cand in (
            os.path.join(_PROJECT_ROOT, ".agents", "engine"),
            os.path.join(_PROJECT_ROOT, ".claude", "engine"),
            os.path.join(_PROJECT_ROOT, "kit", "shared", "engine"),
        ):
            if os.path.isfile(os.path.join(cand, "telemetry.py")):
                if cand not in sys.path:
                    sys.path.insert(0, cand)
                from telemetry import emit_otel_span
                emit_otel_span(
                    span_kind="hook_guard",
                    name="check-read-and-secrets",
                    actor_role=actor or "main",
                    attrs={"hook.decision": "deny", "target_path": os.path.basename(raw_path), "reason": reason[:180]},
                    status="ERROR",
                    error_type="READ_POLICY_BLOCK",
                )
                break
    except Exception:
        pass


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] in ("--self-test", "--test"):
        return _self_test()

    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.stderr.write("BLOCKED: check-read-and-secrets could not parse hook JSON (fail-closed).\n")
        return 2

    is_agy = "toolCall" in data
    is_cursor = "hook_event_name" in data and str(data.get("hook_event_name", ""))[:1].islower()
    actor = resolve_actor(data)
    raw_path = extract_target_path(data)
    reason = classify_read(actor, raw_path)

    if reason:
        _emit_span_safe(actor, raw_path, reason)
        if is_agy:
            sys.stdout.write(json.dumps({"decision": "deny", "reason": f"BLOCKED: {reason}"}) + "\n")
            return 0
        if is_cursor:
            deny_msg = f"BLOCKED: {reason}"
            sys.stdout.write(json.dumps({
                "permission": "deny",
                "agent_message": deny_msg,
                "user_message": deny_msg,
            }) + "\n")
            return 2
        sys.stderr.write(f"BLOCKED: {reason}\n")
        return 2

    if is_agy:
        sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")
    elif is_cursor:
        sys.stdout.write(json.dumps({"permission": "allow"}) + "\n")
    return 0


def _self_test() -> int:
    BLOCK, ALLOW = True, False
    vectors = [
        (None,        ".env",                           BLOCK),
        ("developer", ".env.production",                BLOCK),
        ("developer", "config/.env.local",              BLOCK),
        ("developer", ".env.example",                   ALLOW),
        ("analyst",   ".env.template",                  ALLOW),
        ("developer", "certs/server.pem",               BLOCK),
        (None,        "~/.ssh/id_ed25519",              BLOCK),
        (None,        "~/.aws/credentials",             BLOCK),
        ("analyst",   ".agents/engine/mcp_server.py",   BLOCK),
        ("architect", "bin/sdlc-ctx",                   BLOCK),
        ("qa",        ".sdlc/branches/main.db",         BLOCK),
        (None,        "kit/shared/engine/services.py",  ALLOW),  # plain default session developing kit
        ("analyst",   "context/project.md",             ALLOW),
        ("developer", "src/auth/service.py",            ALLOW),
    ]
    fails = 0
    for actor, path, expect_block in vectors:
        blocked = classify_read(actor, path) is not None
        ok = blocked == expect_block
        fails += not ok
        print(f"  [{'PASS' if ok else 'FAIL'}] actor={str(actor or 'MAIN'):10} {'BLOCK' if blocked else 'allow'} :: {path}")
    print(f"\n  {len(vectors) - fails}/{len(vectors)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
