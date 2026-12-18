#!/usr/bin/env python3
"""
Shared preToolUse hook: validate a write's target path against the actor's allowed globs.

DUAL-PLATFORM (one source, two hosts):
  • Kiro  — each agent wires its own fs_write hook and passes the agent NAME as argv[1]; the
    target path arrives as tool_input.path. The allow-list is the SINGLE SOURCE OF TRUTH in
    .kiro/agents/<agent>.json → toolsSettings.write.allowedPaths (this hook READS it).
  • Claude Code — ONE PreToolUse(Write|Edit|MultiEdit) hook in .claude/settings.json fires for
    EVERY actor with NO argv; the role arrives in the stdin JSON as `agent_type` (ABSENT for the
    MAIN SESSION), and the target path as tool_input.file_path. Claude agents are .md (no JSON
    allow-list), so this hook falls back to the built-in role policy below — UNLESS a Kiro-style
    .kiro/agents/<role>.json is present (a dual-target project), in which case that JSON wins.

ACTOR → ALLOWED PATHS:
  developer                         → code + tests + config (broad)
  analyst / architect / qa          → openspec/** (+ each role's extra dirs) — NO src/
  onboarder / context-refresh       → context/** + openspec/**
  main session (Claude, no agent)   → openspec/** + baton only — the orchestrator NEVER writes code

ROOT-ONLY SHARED WORKSPACE:
  Every shared workspace (context/, memory/, docs/, openspec/) and the shared config files live ONCE
  at the project root — NO per-platform copy and NO symlink. Both hosts write them via the ROOT path
  (`context/…`, `memory/…`, `docs/…`, `openspec/…`); the allow-lists below name ONLY those root paths.
  A write aimed at a platform dir (`.claude/context/…` or `.kiro/context/…`) is therefore BLOCKED on
  both hosts — that path is not a workspace, the root is. "một gốc duy nhất, không symlink".

Glob semantics:
  "dir/**"      → anything under dir/        (prefix match)
  "*.config.ts" → any path ending .config.ts (fnmatch; * spans '/')
  "package.json"→ exact path / basename match

Exit 0 = allowed, Exit 2 = blocked (or misconfigured → deny by default).
Self-test: `python3 check-write-path.py --self-test`.
"""
import json, sys, os, fnmatch, re

# Capture this script's absolute path BEFORE any chdir (correct even if __file__ is relative).
_SCRIPT = os.path.abspath(__file__)
# The kit SOURCE tree runs this same file one level deeper (kit/shared/agents/scripts/) than any
# DEPLOYED copy (<root>/.kiro/agents/scripts/ or <root>/.claude/agents/scripts/) — an extra "kit"
# wrapper directory. Detect it so the "parents up to root" count below stays correct in both trees;
# otherwise self-test (run directly against the source repo) climbs one level short, lands cwd at
# <repo>/kit instead of <repo>, and every find_agent_json() lookup silently misses the real
# .kiro/agents/<agent>.json — falling back to the built-in policy without anyone noticing.
_IS_KIT_SOURCE = "/kit/shared/agents/scripts" in _SCRIPT.replace("\\", "/")
_UP = ("..", "..", "..", "..") if _IS_KIT_SOURCE else ("..", "..", "..")
# Hook robustness: a Bash `cd` in the session can leave this hook's cwd inside a project subdir
# (the host may run hooks from the session cwd), which would break the cwd-relative target-path
# resolution and the .snapshots/ writes below. The installed script lives at
# <root>/<platform>/agents/scripts/, so the project root is three parents up (four in the kit source
# tree) — chdir there so every relative path resolves from the root. Affects only THIS subprocess,
# never the caller's shell, and is a no-op when cwd is already the root.
try:
    os.chdir(os.path.join(os.path.dirname(_SCRIPT), *_UP))
except OSError:
    pass

# Project root = three parents up from the installed script (four in the kit source tree; see
# _IS_KIT_SOURCE above). Derived from _SCRIPT (not cwd) so it is correct even if a Bash `cd` moved
# the session.
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(_SCRIPT), *_UP))

# Per-project EXTRA write roots, declared once in sdlc.config.json `paths` and MERGED into the
# developer/qa allow-list at decide() time on BOTH hosts. WHY: the built-in allow-lists (Claude
# _DEVELOPER + the Kiro <agent>.json) are kit-managed and regenerated on every `--force`, so a project
# whose code lives outside the standard roots (e.g. nwidart/laravel-modules → Modules/<Name>/) cannot
# durably edit them in place. Instead it sets `paths.code_roots` / `paths.test_roots` in sdlc.config.json
# (which init now PRESERVES across --force). developer gets code_roots + test_roots; qa gets test_roots
# ONLY (its test-only fence must never widen to product code). _CONFIG_OVERRIDE lets the self-test inject
# a config without disk I/O.
_CONFIG_OVERRIDE = None


def _load_project_config():
    if _CONFIG_OVERRIDE is not None:
        return _CONFIG_OVERRIDE
    for cand in (os.path.join(_PROJECT_ROOT, "sdlc.config.json"),
                 os.path.join(os.getcwd(), "sdlc.config.json")):
        try:
            with open(cand, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            continue
    return {}


def project_extra_paths(actor):
    """Extra write globs from sdlc.config.json `paths`, scoped by role. developer → code+test roots
    (it writes both); qa → test roots ONLY. Other roles never receive project roots. Returns []."""
    if actor not in ("developer", "qa"):
        return []
    paths = (_load_project_config().get("paths") or {})
    code = [p for p in (paths.get("code_roots") or []) if isinstance(p, str) and p.strip()]
    test = [p for p in (paths.get("test_roots") or []) if isinstance(p, str) and p.strip()]
    return (code + test) if actor == "developer" else test


# Which host fired this hook? The script is installed at BOTH .kiro/agents/scripts/ and
# .claude/agents/scripts/; its own path tells us which one ran. The policy SOURCE is chosen by
# host (see decide()): on Claude the built-in policy below is authoritative — a stray
# .kiro/agents/<role>.json from a dual-target install must NOT win. (Both the JSON allow-lists and
# the built-in policy now name ROOT paths only — context/**, memory/**, openspec/** — never a
# platform-prefixed path, since the shared workspace lives once at the root with no symlink.)
_SCRIPT_NORM = _SCRIPT.replace("\\", "/")
IS_CLAUDE_HOST = any(tag in _SCRIPT_NORM for tag in ("/.claude/", "/.agents/", "/.codex/", "/.cursor/"))
_SAFE_ENV_NAMES = frozenset({".env.example", ".env.sample", ".env.template", ".env.test", ".env.dist"})
_HARNESS_PROTECTED_PREFIXES = (
    ".agents/", ".claude/", ".codex/", ".cursor/", ".kiro/agents/", ".harness/", "bin/sdlc-", ".sdlc/"
)


def secret_or_harness_denied(actor, norm: str):
    """Universal fail-closed protection for secret files and harness self-protection for named roles."""
    if not norm:
        return None
    base = os.path.basename(norm).lower()
    if base == ".env" or (base.startswith(".env.") and base not in _SAFE_ENV_NAMES):
        if os.environ.get("SDLC_ALLOW_ENV_EDIT") != "1":
            return f"BLOCKED: writing to secret file '{norm}' is prohibited (edit '.env.example' instead).\n"
    if base.endswith((".pem", ".key")) or "id_rsa" in base or "id_ed25519" in base:
        return f"BLOCKED: writing to private key file '{norm}' is prohibited.\n"
    if actor is not None:
        for pref in _HARNESS_PROTECTED_PREFIXES:
            if norm.startswith(pref) or norm == pref.rstrip("/"):
                return (
                    f"BLOCKED: role '{actor}' may not modify harness/engine path '{norm}'. "
                    f"Harness changes require a human-approved evolution proposal.\n"
                )
    return None

# --- Built-in role policy (mirror of the Kiro agent JSON allowedPaths). Authoritative on the
#     Claude host; on Kiro the agent's own JSON wins via load_allowed_paths(). Every shared
#     workspace is ROOT-relative (context/**, memory/**, docs/**, openspec/**) — no per-platform
#     copy/symlink, so a platform-prefixed write target never appears (see the module docstring). ---
def _mem(claude_host):
    # memory/ lives once at the project root (no symlink); both hosts write it via the root path.
    return ["memory/**"]

def _baton(claude_host):
    return ["openspec/**"] + _mem(claude_host)

# The ORCHESTRATOR may write ONLY the CPP baton/state files (all underscore-prefixed) + the
# cross-spec bridge + memory — NEVER the phase DELIVERABLES (proposal.md, design.md, tasks.md,
# specs/**, *-report.md; none underscore-prefixed). This is the deterministic guard that forces the
# orchestrator to DELEGATE S1–S5 to the role agents instead of producing the artifacts itself.
def _orch(claude_host):
    return ["openspec/changes/**/_*.md", "openspec/changes/**/_*.json",
            "openspec/changes/**/_*.jsonl", "openspec/_*.md"] + _mem(claude_host)

_DEVELOPER = [
    "src/**", "app/**", "apps/**", "lib/**", "pkg/**", "internal/**", "cmd/**",
    "prisma/**", "migrations/**", "database/**", "db/**",
    "test/**", "tests/**", "e2e/**", "spec/**", "__tests__/**",
    "docker/**", "scripts/**", "config/**", ".github/**",
    "package.json", "composer.json", "pyproject.toml", "Makefile", "Dockerfile",
    "README.md", "*.config.ts", "*.config.js", "*.config.mjs", "*tsconfig.json",
]


def policy_for(actor, claude_host):
    """Built-in allow-list for an actor on the given host (actor is None for the main session).
    Every shared workspace is named by its ROOT path only (no per-platform copy/symlink)."""
    baton = _baton(claude_host)
    table = {
        "developer": _DEVELOPER + baton,
        "analyst":   ["openspec/**"] + baton,
        "architect": ["openspec/**"] + baton,
        "qa":        ["openspec/**", "test/**", "tests/**", "e2e/**", "spec/**", "__tests__/**"] + baton,
        "onboarder": ["context/**", "openspec/**"] + baton,
        # intake (pre-S1): prepares the ticket INPUT package only — Redmine/Figma → docs/extra-docs/<ticket_id>-<slug>/
        # (incl. the ui/<screen>.md spec files). docs/ lives once at the project root (no symlink). No
        # specs, no code; the analyst authors proposal.md + deltas from this package at S1/S2. It may
        # touch ONLY the underscore-prefixed baton (like the orchestrator), never broad openspec/** —
        # so it cannot ghost-write a deliverable such as proposal.md.
        "intake": ["docs/extra-docs/**"] + _orch(claude_host),
        # context-refresh: incremental re-sync of the context contract (same fence family as onboarder).
        "context-refresh": ["context/**", "openspec/**"] + baton,
        # The orchestrator (sdlc-full / sdlc-fast) writes ONLY baton/state (underscore-prefixed) — never
        # phase deliverables (forces delegation; see _orch). A bare main session (no agent_type) is the
        # user's own DEFAULT session, handled separately in decide() — unrestricted.
        "sdlc-full": _orch(claude_host),
        "sdlc-fast": _orch(claude_host),
    }
    if actor in table:
        return table[actor]
    return list(baton)   # main session (None) + any unknown role → spec/baton only, never src/


def resolve_actor(data, argv=None):
    """Resolve actor across all 5 hosts (Kiro argv[1], Claude/Codex/Cursor/Agy JSON, env)."""
    argv = sys.argv if argv is None else argv
    if len(argv) > 1 and str(argv[1]).strip() and not str(argv[1]).startswith("-"):
        return str(argv[1]).strip()
    for key in ("agent_type", "subagent_type", "agentName", "actor", "role"):
        val = (data.get(key) or "").strip()
        if val:
            return val
    env_role = (os.environ.get("SDLC_ACTIVE_ROLE") or "").strip()
    return env_role or None


def find_agent_json(agent: str):
    """Locate <agent>.json. Anchor on _SCRIPT/_PROJECT_ROOT (captured before our own module-level
    chdir), not os.path.abspath(__file__)/os.getcwd() — re-resolving a relative __file__ AFTER we
    already chdir'd would resolve it against the NEW cwd and silently miss the real file."""
    if not agent:
        return None
    script_dir = os.path.dirname(_SCRIPT)  # .../<target>/agents/scripts
    candidates = [
        os.path.join(script_dir, "..", f"{agent}.json"),                       # <target>/agents/<agent>.json
        os.path.join(_PROJECT_ROOT, ".kiro", "agents", f"{agent}.json"),
        os.path.join(_PROJECT_ROOT, "kit", "targets", "kiro", "agents", f"{agent}.json"),  # kit repo (dev/testing)
        os.path.join(_PROJECT_ROOT, "kit", "agents", f"{agent}.json"),         # legacy kit layout
        os.path.join(_PROJECT_ROOT, "agents", f"{agent}.json"),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def load_allowed_paths(agent: str):
    """Kiro source of truth. Returns the JSON allowedPaths list, or None when no JSON is found
    (→ caller falls back to the Claude built-in policy)."""
    path = find_agent_json(agent)
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError):
        return None
    return (cfg.get("toolsSettings", {}).get("write", {}) or {}).get("allowedPaths")


def normalize_path(path: str) -> str:
    """Convert absolute path to project-relative by stripping the workspace root."""
    if not path:
        return path
    if not os.path.isabs(path):
        return path

    cwd = os.getcwd()
    if path.startswith(cwd + "/"):
        return path[len(cwd) + 1 :]

    # Order matters: the loop returns on the FIRST marker that matches, so a marker that can be a
    # nested SUBSTRING of another (openspec/changes/**/specs/**) must come before the more generic
    # one, or a git-worktree path (cwd-strip above doesn't apply — the worktree lives at a sibling
    # dir, not under cwd) gets truncated at the inner "specs/" and never reaches "openspec/",
    # dropping the openspec/** prefix an OpenSpec write needs to match its allow-list.
    markers = [
        "openspec/", "specs/",
        ".kiro/memory/", ".kiro/openspec/", ".kiro/context/", ".kiro/context-map.json",
        ".claude/memory/", ".claude/context/",
        "memory/", "context/", "docs/",
        "src/", "app/", "apps/", "lib/", "pkg/", "internal/", "cmd/",
        "prisma/", "migrations/", "database/", "db/",
        "test/", "tests/", "e2e/", "spec/", "__tests__/", "docker/", "scripts/", "config/", ".github/",
    ]
    for marker in markers:
        idx = path.find("/" + marker)
        if idx != -1:
            return path[idx + 1 :]

    # Fallback: project-root file → match by basename against exact/suffix globs.
    return os.path.basename(path)


def path_allowed(path: str, patterns) -> bool:
    for pat in patterns:
        if pat.endswith("/**") and "**" not in pat[:-3]:
            base = pat[:-3]  # "src/**" -> "src"  (simple trailing-** prefix match — fast path)
            if path == base or path.startswith(base + "/"):
                return True
        elif "**" in pat:
            # Interior/multi ** (e.g. "Modules/**/Tests/**"): match across path segments.
            # ** → any chars (incl. '/'); * → within a single segment. Additive: no existing pattern
            # has an interior **, so this branch never changes legacy trailing-** / fnmatch behavior.
            rx = re.escape(pat).replace(r"\*\*", "\x00").replace(r"\*", "[^/]*").replace("\x00", ".*")
            if re.fullmatch(rx, path):
                return True
        elif any(ch in pat for ch in "*?["):
            if fnmatch.fnmatch(path, pat):
                return True
        elif path == pat:
            return True
    return False


# --- Preservation net: context/ and memory/ hold human-curated / accumulated knowledge. Roles may
#     still reach for a FULL Write here (Edit exists for every Claude role, but a model can pick Write
#     anyway) — one bad generation could wipe curated facts or lessons. Two deterministic backstops run
#     in main() AFTER a write is judged allowed: (1) snapshot the prior file so any clobber is one
#     `cp` from recovery; (2) for memory/*.md, BLOCK a write that would delete an existing "## "
#     section (append-only discipline, like the cross-spec bridge). "ko phá những gì được lưu". ---
_PRESERVE_BASES = ("context/", "memory/",
                   ".claude/context/", ".kiro/context/",
                   ".claude/memory/", ".kiro/memory/")


def is_preserved_target(norm):
    return any(norm.startswith(b) for b in _PRESERVE_BASES)


def canonical_rel(norm):
    """Collapse any platform-prefixed path to its shared-root form (.claude/context/x → context/x)
    so snapshots share ONE history. Defensive only: platform-dir writes are now blocked upstream
    (root-only workspace), so `norm` is already root-relative in practice."""
    for pre in (".claude/", ".kiro/"):
        if norm.startswith(pre):
            return norm[len(pre):]
    return norm


def section_headers(text):
    import re
    return set(re.findall(r'^##\s+(.+?)\s*$', text or "", flags=re.MULTILINE))


def lost_sections(old, new):
    """'## ' headers present in `old` but missing from `new` — memory the write would destroy."""
    return sorted(section_headers(old) - section_headers(new))


def index_entries(text):
    """'- ' digest lines in a memory/<role>/_index.md file (one per past change write-back)."""
    return set(l.rstrip() for l in (text or "").splitlines() if l.lstrip().startswith("- "))


def lost_index_entries(old, new):
    """Digest lines present in `old` but missing from `new` — same append-only discipline as
    lost_sections(), but for the flat '- ' digest format (_index.md has no '## ' headers)."""
    return sorted(index_entries(old) - index_entries(new))


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def snapshot_existing(norm, keep=5):
    """Best-effort: copy the soon-to-be-overwritten file into .snapshots/<canonical>/NNNN.bak
    (rotating, newest `keep` kept). Never raises — a snapshot failure must not block a valid write."""
    try:
        if not os.path.isfile(norm):
            return  # brand-new file: nothing to preserve
        import shutil
        snapdir = os.path.join(".snapshots", canonical_rel(norm))
        os.makedirs(snapdir, exist_ok=True)
        baks = sorted(f for f in os.listdir(snapdir) if f.endswith(".bak"))
        nxt = (int(baks[-1].split(".")[0]) + 1) if baks else 1
        shutil.copy2(norm, os.path.join(snapdir, f"{nxt:04d}.bak"))
        for old in baks[: max(0, len(baks) + 1 - keep)]:  # prune oldest beyond `keep`
            try: os.remove(os.path.join(snapdir, old))
            except OSError: pass
    except Exception:
        pass  # best-effort net — preservation must never break a legitimate write


def projected_content(current, tool_input):
    """The file text AFTER this tool call lands, for whichever write-shaped tool fired:
      • Write      → tool_input.content (the whole new file)
      • Edit       → current with old_string→new_string applied (replace_all honoured)
      • MultiEdit  → current with each of tool_input.edits applied in order
    Returns None when the shape is unrecognised (→ caller skips the content guard, as before).
    WHY: the memory append-only guard used to read only `content`, so an Edit that deleted a '## '
    header sailed through unchecked. Every Claude role carries Edit now, so project it too."""
    content = tool_input.get("content")
    if isinstance(content, str):
        return content
    edits = tool_input.get("edits")
    if not isinstance(edits, list):
        if "old_string" in tool_input or "new_string" in tool_input:
            edits = [tool_input]
        else:
            return None
    text = current or ""
    for e in edits:
        if not isinstance(e, dict):
            continue
        old = e.get("old_string") or ""
        new = e.get("new_string") or ""
        if old == "":
            continue                      # an empty old_string is a no-op / tool-side error
        text = text.replace(old, new) if e.get("replace_all") else text.replace(old, new, 1)
    return text


def preserve(norm, tool_input):
    """Run the two backstops for an ALLOWED write to a preserved target. Returns a deny message
    (caller exits 2) if the memory append-guard trips, else None after taking a snapshot."""
    if not is_preserved_target(norm):
        return None
    crel = canonical_rel(norm)
    new_content = projected_content(read_text(norm), tool_input)
    if crel.startswith("memory/") and crel.endswith(".md") and isinstance(new_content, str):
        if os.path.basename(crel) == "_index.md":
            lost = lost_index_entries(read_text(norm), new_content)
            if lost:
                return (f"BLOCKED: write to {norm} would delete digest entr{'y' if len(lost) == 1 else 'ies'}: "
                        f"{', '.join(lost[:3])}{' …' if len(lost) > 3 else ''}.\n"
                        f"  _index.md is APPEND-ONLY — a full Write must re-include every existing '- ' line.\n"
                        f"  READ it first, keep every line, APPEND your new '- {{change}} ({{date}}): {{lesson}}'\n"
                        f"  line, then WRITE the whole text back.\n")
        else:
            lost = lost_sections(read_text(norm), new_content)
            if lost:
                return (f"BLOCKED: write to {norm} would delete memory section(s): {', '.join(lost)}.\n"
                        f"  memory/ is APPEND-ONLY — a full Write must re-include every existing '## '\n"
                        f"  section. To add a lesson the right way:\n"
                        f"    1. READ {norm} first (get its current full text),\n"
                        f"    2. KEEP every existing '## ' section verbatim,\n"
                        f"    3. APPEND your new '## <date> — <change>: <lesson>' section at the end,\n"
                        f"    4. WRITE the whole concatenated content back.\n"
                        f"  (You may edit a section's BODY in place — just never drop a '## ' header.)\n")
    snapshot_existing(norm)
    return None


# --- Code-file guard: the write fence is PATH-based, so a non-developer role whose fence
#     includes openspec/** (analyst/architect/qa/onboarder/…) could drop an executable SCRIPT
#     (gen_xlsx.py, foo.mjs) into openspec/ and then run it — sidestepping "only developer writes
#     code". This is CONTENT-aware: source/script extensions are developer-only. Roles still write
#     their data artifacts freely (.md/.json/.xlsx/.csv/.yaml/…). The ONE exception is test code in a
#     genuine test dir (test/** tests/** e2e/** spec/** __tests__/**) — qa is explicitly allowed to
#     author tests there, and developer writes code everywhere anyway. "qa sinh artifact dữ liệu,
#     không tự viết + chạy script". ---
_CODE_EXTS = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash",
              ".rb", ".php", ".go", ".rs", ".java", ".pl", ".ps1")
_TEST_DIR_PREFIXES = ("test/", "tests/", "e2e/", "spec/", "__tests__/")


def code_write_denied(actor, norm, claude_host):
    """Return a deny message if `actor` (a non-developer) is writing an executable CODE file outside
    a real test dir, else None. developer may write code anywhere; test code in test dirs is allowed
    for everyone whose fence already reaches it (qa). Keyed on the HOST-PROVIDED actor, never prose."""
    if actor == "developer":
        return None                                  # the one code-writing role
    if not norm or not norm.lower().endswith(_CODE_EXTS):
        return None                                  # data artifact (.md/.json/.xlsx/…) → fine
    if any(norm == p[:-1] or norm.startswith(p) for p in _TEST_DIR_PREFIXES):
        return None                                  # test code in a genuine test dir → allowed
    # Project-configured test roots (sdlc.config.json `paths.test_roots`, e.g. Modules/**/Tests/**)
    # are ALSO legitimate test dirs — qa authors tests there. Reuse the same globs merged into its fence.
    if actor == "qa" and path_allowed(norm, project_extra_paths("qa")):
        return None
    who = actor or "the main session"
    return (f"BLOCKED: {who} cannot write the code/script file {norm}.\n"
            f"  Only the developer agent (S4) writes executable code; other roles write DATA\n"
            f"  artifacts (.md/.json/.xlsx/.csv/.yaml) — and tests under test/** tests/** e2e/**.\n"
            f"  To produce an .xlsx, write your testcases.json and run the kit generator\n"
            f"  (skills/qa-test-design/gen_testcases_xlsx.py) — do NOT author a one-off script.\n")


# --- Legacy shared-file guard: memory/<role>.md and openspec/_cross-spec-context.md were the
#     PRE one-file-per-change paths — every SDLC change appended to the SAME file, which is a
#     guaranteed merge conflict the moment two changes are in flight on separate isolated branches.
#     init.mjs migrates any existing one on upgrade, but a role running under a STALE cached prompt
#     (agent defs only reload at session start — see CLAUDE.md) can still target the old exact path.
#     `memory/**` would otherwise ALLOW it, so hard-block these specific paths and fail LOUDLY
#     instead of silently recreating the shared-file hazard the redesign eliminated. ---
_LEGACY_SHARED_MEMORY_PATHS = frozenset({
    "memory/analyst.md", "memory/architect.md", "memory/developer.md", "memory/qa.md",
    "openspec/_cross-spec-context.md",
})


def legacy_shared_memory_denied(norm):
    """Return a deny message if `norm` is a legacy shared memory/cross-spec path, else None."""
    crel = canonical_rel(norm)
    if crel not in _LEGACY_SHARED_MEMORY_PATHS:
        return None
    new_path = crel.replace('.md', '/<change-name>.md', 1) if crel.startswith('memory/') \
        else 'openspec/_cross-spec-context/<change-name>.md'
    return (f"BLOCKED: {norm} is a legacy SHARED path — every change used to append to it, which\n"
            f"  guarantees a merge conflict once two changes are in flight on separate branches.\n"
            f"  Write to {new_path} instead (one file per change). If your\n"
            f"  agent prompt still says to write {crel} verbatim, your session is running a stale\n"
            f"  cached agent definition — end this session and start a new one so it reloads the\n"
            f"  current kit-shipped prompt (agent defs only reload at session start).\n")


def decide(actor, raw_path, claude_host=None):
    """Return (allowed: bool, allowed_list, normalized_path). Shared by main() and the self-test.
    Policy SOURCE is host-based: Claude host → the built-in role policy (it knows `.claude/…`
    paths); Kiro host → the agent's .kiro JSON (falling back to the built-in policy if absent)."""
    if claude_host is None:
        claude_host = IS_CLAUDE_HOST
    if claude_host and actor is None:
        norm = normalize_path(raw_path)
        if secret_or_harness_denied(None, norm):
            return (False, ["* (secret files blocked)"], norm)
        return (True, ["* (default session — unrestricted)"], norm)
    if claude_host:
        allowed = policy_for(actor, claude_host)            # Claude/Agy/Codex/Cursor host: built-in policy wins
    else:
        allowed = load_allowed_paths(actor) if actor else None  # Kiro JSON = source of truth
        if allowed is None:
            allowed = policy_for(actor, claude_host)        # built-in fallback (host-scoped)
    # Merge per-project code/test roots (sdlc.config.json `paths`) for developer/qa — host-uniform, so
    # it widens the fence identically whether `allowed` came from the Kiro JSON or the Claude built-in.
    if allowed and actor in ("developer", "qa"):
        extra = project_extra_paths(actor)
        if extra:
            allowed = list(allowed) + extra
    if not allowed:
        return (False, allowed, "")
    norm = normalize_path(raw_path)
    if secret_or_harness_denied(actor, norm):
        return (False, allowed, norm)
    if not path_allowed(norm, allowed):
        return (False, allowed, norm)
    # Path is allowed by the glob — but a legacy shared memory/cross-spec path is hard-blocked
    # regardless (see legacy_shared_memory_denied), and a non-developer may not drop an executable
    # script into its (path-allowed) fence. Returns deny on a code file outside a real test dir.
    if legacy_shared_memory_denied(norm):
        return (False, allowed, norm)
    if code_write_denied(actor, norm, claude_host):
        return (False, allowed, norm)
    return (True, allowed, norm)


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("--self-test", "--test"):
        return _self_test()

    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.stderr.write("BLOCKED: check-write-path could not parse hook input (fail-closed).\n")
        sys.exit(2)

    is_agy_hook = "toolCall" in data
    is_cursor_hook = "hook_event_name" in data and str(data.get("hook_event_name", ""))[:1].islower()
    actor = resolve_actor(data)
    ti = data.get("tool_input") or data.get("toolInput") or {}
    tc_args = (data.get("toolCall") or {}).get("args") or {}
    raw_path = ti.get("file_path") or ti.get("path") or tc_args.get("Path") or data.get("file_path") or data.get("path") or ""
    allowed_ok, allowed, norm = decide(actor, raw_path, claude_host=IS_CLAUDE_HOST or is_agy_hook or is_cursor_hook)

    def _finish_allow():
        if is_agy_hook:
            sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")
        elif is_cursor_hook:
            sys.stdout.write(json.dumps({"permission": "allow"}) + "\n")
        sys.exit(0)

    def _emit_span_safe(reason_msg: str):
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
                        name="check-write-path",
                        actor_role=actor or "main",
                        attrs={
                            "hook.decision": "deny",
                            "target_path": norm or os.path.basename(raw_path or ""),
                            "reason": reason_msg.strip().splitlines()[0][:180],
                        },
                        status="ERROR",
                        error_type="WRITE_POLICY_BLOCK",
                    )
                    break
        except Exception:
            pass

    def _finish_deny(msg: str):
        _emit_span_safe(msg)
        if is_agy_hook:
            sys.stdout.write(json.dumps({"decision": "deny", "reason": msg.strip()}) + "\n")
            sys.exit(0)
        if is_cursor_hook:
            sys.stdout.write(json.dumps({
                "permission": "deny",
                "agent_message": msg.strip(),
                "user_message": msg.strip(),
            }) + "\n")
            sys.exit(2)
        sys.stderr.write(msg)
        sys.exit(2)

    if allowed is None or (not allowed):
        who = actor or "the main session"
        _finish_deny(f"BLOCKED: no write allow-list resolved for '{who}' (fail-closed).\n")

    if allowed_ok:
        deny = preserve(norm, ti)   # snapshot context/memory; block a memory-section deletion
        if deny:
            _finish_deny(deny)
        _finish_allow()

    sec_deny = secret_or_harness_denied(actor, norm)
    if sec_deny:
        _finish_deny(sec_deny)

    if path_allowed(norm, allowed):
        legacy_deny = legacy_shared_memory_denied(norm)
        if legacy_deny:
            _finish_deny(legacy_deny)
        code_deny = code_write_denied(actor, norm, IS_CLAUDE_HOST or is_agy_hook)
        if code_deny:
            _finish_deny(code_deny)

    who = actor or "the main session (orchestrator)"
    _finish_deny(
        f"BLOCKED: {who} cannot write to {norm}.\n"
        f"  Allowed: {', '.join(allowed[:6])}{' …' if len(allowed) > 6 else ''}\n"
        f"  Code is written ONLY by the developer agent (S4); other roles write specs/artifacts.\n"
    )


def _self_test():
    """Vectors: (argv_agent, agent_type, raw_path, expect_allow)."""
    ALLOW, BLOCK = True, False
    vectors = [
        # --- Kiro: agent name via argv, allow-list from .kiro/agents/<agent>.json ---
        ("developer", None, "src/app.ts",                       ALLOW),
        ("developer", None, "tests/app.spec.ts",                ALLOW),
        ("developer", None, "random/elsewhere.txt",             BLOCK),
        ("developer", None, "memory/developer.md",              BLOCK),  # legacy shared path — hard-blocked
        ("developer", None, "memory/developer/fix-login-401.md", ALLOW),  # per-change memory fragment
        ("developer", None, "memory/developer/_index.md",        ALLOW),  # role-memory digest, not legacy shared path
        ("developer", None, "pkg/service.go",                   ALLOW),  # Go layout
        ("developer", None, "internal/util.go",                ALLOW),
        ("developer", None, "cmd/app/main.go",                  ALLOW),
        ("developer", None, "e2e/login.spec.ts",                ALLOW),
        ("developer", None, "pyproject.toml",                   ALLOW),  # FastAPI/Python stack
        ("analyst",   None, "openspec/changes/x/proposal.md",   ALLOW),
        ("analyst",   None, "src/app.ts",                       BLOCK),  # analyst-openspec-only
        ("analyst",   None, "docs/knowledge/x.md",              BLOCK),  # least-privilege: no docs/ write
        ("analyst",   None, "memory/analyst.md",                BLOCK),  # legacy shared path — hard-blocked
        ("analyst",   None, "memory/analyst/user-profile.md",   ALLOW),  # per-change memory fragment
        ("architect", None, "openspec/changes/x/design.md",     ALLOW),  # architect writes design via openspec
        ("architect", None, "docs/design.md",                   BLOCK),  # least-privilege: openspec-only now
        ("architect", None, "src/app.ts",                       BLOCK),
        ("architect", None, "memory/architect.md",              BLOCK),  # legacy shared path — hard-blocked
        ("architect", None, "memory/architect/user-profile.md", ALLOW),  # per-change memory fragment
        ("qa",        None, "tests/e2e.spec.ts",                ALLOW),
        ("qa",        None, "src/app.ts",                       BLOCK),
        ("qa",        None, "memory/qa.md",                     BLOCK),  # legacy shared path — hard-blocked
        ("qa",        None, "memory/qa/user-profile.md",        ALLOW),  # per-change memory fragment
        ("sdlc-full", None, "openspec/changes/x/_state.json",   ALLOW),  # baton (underscore-prefixed)
        ("sdlc-full", None, "openspec/_cross-spec-context.md",  BLOCK),  # legacy shared path — hard-blocked
        ("sdlc-full", None, "openspec/_cross-spec-context/user-profile.md", ALLOW),  # per-change cross-spec fragment
        ("sdlc-full", None, "openspec/changes/x/design.md",     BLOCK),  # DELIVERABLE → must delegate to architect
        ("sdlc-full", None, "openspec/changes/x/proposal.md",   BLOCK),  # DELIVERABLE → must delegate to analyst
        ("sdlc-full", None, "src/app.ts",                       BLOCK),  # never writes code
        ("onboarder", None, "context/project.md",               ALLOW),  # root context (no symlink)
        ("onboarder", None, ".kiro/context/project.md",          BLOCK),  # platform dir is NOT a write target
        ("intake",    None, "docs/extra-docs/user-profile/intake.md",       ALLOW),
        ("intake",    None, "docs/extra-docs/user-profile/ui/login.md",     ALLOW),  # ui/ screen spec
        ("intake",    None, "openspec/changes/x/_state.json",   ALLOW),  # baton ok
        ("intake",    None, "openspec/changes/x/proposal.md",   BLOCK),  # NOT a spec author
        ("intake",    None, "src/app.ts",                       BLOCK),  # never code
        ("context-refresh", None, "context/stack.md",           ALLOW),  # root context (no symlink)
        ("context-refresh", None, "context/conventions.md",     ALLOW),
        ("context-refresh", None, ".kiro/context/stack.md",     BLOCK),  # platform dir is NOT a write target
        ("context-refresh", None, "src/app.ts",                 BLOCK),  # never code
        # --- Claude: role via stdin agent_type (no argv), built-in policy ---
        (None, "developer", "src/app.ts",                       ALLOW),  # developer-allowed
        (None, "developer", "/abs/proj/src/models.py",          ALLOW),  # absolute, normalized
        (None, "developer", "secrets.txt",                      BLOCK),
        (None, "developer", "memory/developer.md",              BLOCK),  # legacy shared path — hard-blocked
        (None, "developer", "memory/developer/fix-login-401.md", ALLOW),  # per-change memory fragment
        (None, "developer", "memory/developer/_index.md",        ALLOW),  # role-memory digest, not legacy shared path
        (None, "developer", ".claude/memory/developer.md",      BLOCK),  # platform dir is NOT a write target
        (None, "developer", ".kiro/memory/developer.md",        BLOCK),  # foreign platform dir — also not a target
        (None, None,        "openspec/changes/x/proposal.md",   ALLOW),  # default session — unrestricted
        (None, None,        "src/app.ts",                       ALLOW),  # default session = the user's own
        (None, "sdlc-full", "openspec/changes/x/_state.json",   ALLOW),  # orchestrator agent — baton only
        (None, "sdlc-full", "openspec/_cross-spec-context/user-profile.md", ALLOW),  # per-change cross-spec fragment
        (None, "sdlc-full", "openspec/changes/x/design.md",     BLOCK),  # DELIVERABLE → must delegate to architect
        (None, "sdlc-full", "src/app.ts",                       BLOCK),  # never writes code
        (None, "analyst",   "openspec/specs/auth/spec.md",      ALLOW),  # analyst-openspec-only
        (None, "analyst",   "docs/knowledge/x.md",              BLOCK),  # least-privilege: no docs/ write
        (None, "analyst",   "src/app.ts",                       BLOCK),
        (None, "analyst",   "memory/analyst.md",                BLOCK),  # legacy shared path — hard-blocked
        (None, "analyst",   "memory/analyst/user-profile.md",   ALLOW),  # per-change memory fragment
        (None, "architect", "openspec/changes/x/design.md",     ALLOW),  # architect-openspec-only
        (None, "architect", "docs/design.md",                   BLOCK),  # least-privilege: openspec-only now
        (None, "architect", "memory/architect.md",              BLOCK),  # legacy shared path — hard-blocked
        (None, "architect", "memory/architect/user-profile.md", ALLOW),  # per-change memory fragment
        (None, "qa",        "tests/unit.spec.ts",               ALLOW),
        (None, "qa",        "src/app.ts",                       BLOCK),
        (None, "qa",        "memory/qa.md",                     BLOCK),  # legacy shared path — hard-blocked
        (None, "qa",        "memory/qa/user-profile.md",        ALLOW),  # per-change memory fragment
        (None, "developer", "pkg/service.go",                   ALLOW),  # Go layout
        (None, "developer", "internal/util.go",                ALLOW),
        (None, "developer", "cmd/app/main.go",                  ALLOW),
        (None, "developer", "e2e/login.spec.ts",                ALLOW),
        (None, "developer", "pyproject.toml",                   ALLOW),  # FastAPI/Python stack
        (None, "onboarder", "context/project.md",                ALLOW),  # root context (no symlink)
        (None, "onboarder", ".claude/context/project.md",        BLOCK),  # platform dir is NOT a write target
        (None, "onboarder", ".kiro/context/project.md",          BLOCK),  # foreign platform dir — also not a target
        (None, "onboarder", "src/app.ts",                       BLOCK),
        (None, "intake",    "docs/extra-docs/user-profile/intake.md", ALLOW),  # root docs (no symlink)
        (None, "intake",    "docs/extra-docs/user-profile/ui/login.md", ALLOW),  # ui/ screen spec
        (None, "intake",    ".claude/docs/extra-docs/x/figma/screen.png", BLOCK),  # platform dir is NOT a write target
        (None, "intake",    ".kiro/docs/extra-docs/x/intake.md", BLOCK),  # foreign platform dir — also not a target
        (None, "intake",    "openspec/changes/x/proposal.md",   BLOCK),  # not a spec author
        (None, "intake",    "src/app.ts",                       BLOCK),  # never code
        (None, "context-refresh", "context/conventions.md",     ALLOW),  # root context (no symlink)
        (None, "context-refresh", ".claude/context/stack.md",   BLOCK),  # platform dir is NOT a write target
        (None, "context-refresh", ".kiro/context/stack.md",     BLOCK),  # foreign platform dir — also not a target
        (None, "context-refresh", "src/app.ts",                 BLOCK),  # never code
        # --- CONTENT guard: non-developer may not drop an executable script into its path-fence ---
        ("qa",        None, "openspec/changes/x/qa/gen_xlsx.py", BLOCK),  # the exact bypass we are closing
        ("qa",        None, "openspec/changes/x/qa/testcases.json", ALLOW),  # data artifact → fine
        ("qa",        None, "openspec/changes/x/qa/testcases.xlsx", ALLOW),  # data artifact → fine
        ("qa",        None, "openspec/changes/x/qa/coverage_summary.md", ALLOW),  # data artifact → fine
        ("qa",        None, "tests/e2e/login.spec.ts",          ALLOW),  # test code in a real test dir → allowed
        ("analyst",   None, "openspec/changes/x/helper.js",     BLOCK),  # analyst can't author scripts either
        ("architect", None, "openspec/changes/x/gen.mjs",       BLOCK),
        ("developer", None, "src/util.py",                      ALLOW),  # developer writes code anywhere
        (None, "qa",        "openspec/changes/x/qa/gen_xlsx.py", BLOCK),  # same on Claude host
        (None, "qa",        "openspec/changes/x/qa/testcases.xlsx", ALLOW),
        (None, "qa",        "tests/e2e/login.spec.ts",          ALLOW),  # test code allowed
        (None, "analyst",   "openspec/changes/x/run.sh",        BLOCK),
        (None, "developer", "scripts/build.sh",                 ALLOW),  # developer code → fine
    ]
    fails = 0
    for argv_agent, agent_type, raw_path, expect in vectors:
        data = {} if agent_type is None else {"agent_type": agent_type}
        argv = ["check-write-path.py"] + ([argv_agent] if argv_agent else [])
        actor = resolve_actor(data, argv=argv)
        # Exercise the REAL decide() with the host that fired (kiro vector ⇒ Kiro host via argv;
        # claude vector ⇒ Claude host via agent_type), so host-based source selection is under test.
        allowed_ok, allowed, _ = decide(actor, raw_path, claude_host=(argv_agent is None))
        ok = allowed_ok == expect
        fails += not ok
        tag = "PASS" if ok else "FAIL"
        host = "kiro " if argv_agent else "claude"
        sys.stdout.write(f"  [{tag}] {host} actor={str(argv_agent or agent_type or 'MAIN'):10} "
                         f"{'allow' if allowed_ok else 'BLOCK'} :: {raw_path}\n")
    total = len(vectors)

    # --- preservation: memory append-guard (pure section-loss logic, no filesystem) ---
    mem_old = "## Lesson A\nbody\n## Lesson B\nbody\n"
    mem_checks = [
        ("keep all + append", mem_old + "## Lesson C\nz\n",      []),            # safe
        ("edit body only",    "## Lesson A\nEDITED\n## Lesson B\nb\n", []),       # safe (headers intact)
        ("drop a section",    "## Lesson A\nbody\n",             ["Lesson B"]),   # UNSAFE → would block
        ("wipe everything",   "",                                ["Lesson A", "Lesson B"]),
    ]
    for label, new, expect in mem_checks:
        got = lost_sections(mem_old, new)
        ok = got == expect
        fails += not ok
        total += 1
        sys.stdout.write(f"  [{'PASS' if ok else 'FAIL'}] mem-guard {label:18} lost={got}\n")

    # --- preservation: Edit/MultiEdit must be projected onto the current text so the same guard
    #     sees what the file will BECOME (an Edit dropping a '## ' header used to slip through) ---
    proj_checks = [
        ("write passthrough", {"content": "X"},                                                     "X"),
        ("edit body",         {"old_string": "body\n## Lesson B", "new_string": "EDITED\n## Lesson B"}, []),
        ("edit drops header", {"old_string": "## Lesson B\nbody\n", "new_string": ""},                 ["Lesson B"]),
        ("multiedit drops",   {"edits": [{"old_string": "## Lesson A\n", "new_string": ""},
                                          {"old_string": "## Lesson B\n", "new_string": "## Lesson B2\n"}]}, ["Lesson A", "Lesson B"]),
        ("edit replace_all",  {"old_string": "body", "new_string": "b", "replace_all": True},          []),
        ("unknown shape",     {"path": "x"},                                                          None),
    ]
    for label, ti, expect in proj_checks:
        proj = projected_content(mem_old, ti)
        got = proj if (expect is None or isinstance(expect, str)) else lost_sections(mem_old, proj)
        ok = got == expect
        fails += not ok
        total += 1
        sys.stdout.write(f"  [{'PASS' if ok else 'FAIL'}] edit-proj {label:18} got={got!r}\n")

    # --- preservation: _index.md digest append-only guard (flat '- ' lines, no '## ' headers) ---
    idx_old = "- fix-login-401 (2026-07-01): session token not invalidated on logout\n- add-cart-limit (2026-07-03): qty cap off-by-one\n"
    idx_checks = [
        ("keep all + append", idx_old + "- new-change (2026-07-06): lesson\n", []),
        ("wipe everything",   "",                                            ["- add-cart-limit (2026-07-03): qty cap off-by-one", "- fix-login-401 (2026-07-01): session token not invalidated on logout"]),
        ("drop one entry",    "- fix-login-401 (2026-07-01): session token not invalidated on logout\n", ["- add-cart-limit (2026-07-03): qty cap off-by-one"]),
    ]
    for label, new, expect in idx_checks:
        got = lost_index_entries(idx_old, new)
        ok = got == expect
        fails += not ok
        total += 1
        sys.stdout.write(f"  [{'PASS' if ok else 'FAIL'}] index-guard {label:18} lost={got}\n")

    # --- normalize_path: git-worktree path (sibling dir, cwd-strip doesn't apply) must fall back to
    #     the "openspec/" marker, not the nested "specs/" one, or an openspec/**/specs/** write gets
    #     truncated to specs/** and wrongly denied (real incident: analyst blocked writing spec.md
    #     from inside a worktree at a sibling path). ---
    npz = [
        ("/tmp/some-other-worktree/openspec/changes/x/specs/foo/spec.md", "openspec/changes/x/specs/foo/spec.md"),
        ("/tmp/some-other-worktree/openspec/specs/foo/spec.md",           "openspec/specs/foo/spec.md"),
    ]
    for raw, expect in npz:
        got = normalize_path(raw)
        ok = got == expect
        fails += not ok
        total += 1
        sys.stdout.write(f"  [{'PASS' if ok else 'FAIL'}] normalize_path worktree :: {raw} -> {got}\n")

    # --- per-project code/test roots (sdlc.config.json `paths`) merged into the developer/qa fence ---
    global _CONFIG_OVERRIDE
    _CONFIG_OVERRIDE = {"paths": {"code_roots": ["Modules/**"], "test_roots": ["Modules/**/Tests/**"]}}
    pp = [
        # (actor, claude_host, raw_path, expect)
        ("developer", True,  "Modules/Billing/Service.php",          ALLOW),  # code_root → dev writes code (Claude)
        ("developer", False, "Modules/Billing/Service.php",          ALLOW),  # same on Kiro host (JSON base + merge)
        ("developer", True,  "Modules/Billing/Tests/UnitTest.php",   ALLOW),  # dev also writes module tests
        ("qa",        True,  "Modules/Billing/Tests/UnitTest.php",   ALLOW),  # test_root (interior **) → qa writes tests
        ("qa",        False, "Modules/Sales/Tests/Feature/XTest.php",ALLOW),  # nested under Tests/ on Kiro host
        ("qa",        True,  "Modules/Billing/Service.php",          BLOCK),  # qa stays TEST-ONLY (not product code)
        ("analyst",   True,  "Modules/Billing/Service.php",          BLOCK),  # non-dev/qa never receive project roots
        ("developer", True,  "Modules/Billing/sub/deep/File.php",    ALLOW),  # code_root is recursive
    ]
    for actor, ch, raw, expect in pp:
        allowed_ok, _, _ = decide(actor, raw, claude_host=ch)
        ok = allowed_ok == expect
        fails += not ok
        total += 1
        host = "kiro " if not ch else "claude"
        sys.stdout.write(f"  [{'PASS' if ok else 'FAIL'}] proj-path {host} {actor:9} {'allow' if allowed_ok else 'BLOCK'} :: {raw}\n")
    # default repos (no/empty paths) are UNAFFECTED — Modules/ stays blocked for both hosts
    _CONFIG_OVERRIDE = {"paths": {"code_roots": [], "test_roots": []}}
    for actor, ch, raw, expect in [("developer", True, "Modules/X/A.php", BLOCK), ("developer", False, "Modules/X/A.php", BLOCK)]:
        allowed_ok, _, _ = decide(actor, raw, claude_host=ch)
        ok = allowed_ok == expect
        fails += not ok
        total += 1
        sys.stdout.write(f"  [{'PASS' if ok else 'FAIL'}] proj-path(empty) {'kiro ' if not ch else 'claude'} {actor:9} {'allow' if allowed_ok else 'BLOCK'} :: {raw}\n")
    _CONFIG_OVERRIDE = None

    sys.stdout.write(f"\n  {total - fails}/{total} passed"
                     f"{'' if not fails else f' — {fails} FAILED'}\n")
    return 1 if fails else 0


if __name__ == "__main__":
    rc = main()
    if rc is not None:
        sys.exit(rc)
