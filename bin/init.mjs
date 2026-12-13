#!/usr/bin/env node
// kiro-sdlc-kit — init CLI
// Materializes the SDLC kit into a target project for one or more PLATFORMS:
//   • kiro   → .kiro/   (Kiro IDE agent defs, KB, hooks)
//   • claude → .claude/ (Claude Code subagents, commands, settings, hooks)
// One source (kit/shared + kit/targets/<platform>) emits each target.
// Zero runtime dependencies (Node >= 18 built-ins only).

import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync, statSync, lstatSync, copyFileSync, cpSync, rmSync, rmdirSync, renameSync, symlinkSync, readlinkSync, realpathSync, chmodSync } from 'node:fs';
import { join, dirname, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createInterface } from 'node:readline/promises';
import { stdin, stdout, argv, exit, env } from 'node:process';
import { homedir } from 'node:os';
import { execSync } from 'node:child_process';
import { applyContextMap } from './lib/context-map.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));
const KIT_ROOT = resolve(__dirname, '..');
const KIT_SRC = join(KIT_ROOT, 'kit');
const SHARED_SRC = join(KIT_SRC, 'shared');
const CANONICAL_SRC = join(KIT_SRC, 'canonical');
const TARGETS_SRC = join(KIT_SRC, 'targets');
const KIT_VERSION = (() => {
  try { return JSON.parse(readFileSync(join(KIT_ROOT, 'package.json'), 'utf8')).version || '0.0.0'; }
  catch { return '0.0.0'; }
})();

// Per-platform output directory under the user's project (5 targets — Locked Decision D1).
const TARGET_DIRS = { agy: '.agents', claude: '.claude', codex: '.codex', cursor: '.cursor', kiro: '.kiro' };
const KNOWN_TARGETS = Object.keys(TARGET_DIRS);

// ---- args ----
// Extract --title and --target (both value-taking) first so their values are never
// mistaken for the TARGET positional.
const rawArgs = argv.slice(2);
let TITLE = null;
let TARGET_OPT = null;
const args = [];
for (let i = 0; i < rawArgs.length; i++) {
  const a = rawArgs[i];
  if (a === '--title') TITLE = rawArgs[++i] ?? null;
  else if (a.startsWith('--title=')) TITLE = a.slice('--title='.length);
  else if (a === '--target') TARGET_OPT = rawArgs[++i] ?? null;
  else if (a.startsWith('--target=')) TARGET_OPT = a.slice('--target='.length);
  else args.push(a);
}
const flags = new Set(args.filter((a) => a.startsWith('--')));
const positional = args.filter((a) => !a.startsWith('--'));
const TARGET = resolve(positional[0] || '.');
const FORCE = flags.has('--force');
const YES = flags.has('--yes') || flags.has('-y');
const CHECK = flags.has('--check') || flags.has('--dry-run');
const GITIGNORE = flags.has('--gitignore');       // force-write the kit .gitignore block (no prompt)
const NO_GITIGNORE = flags.has('--no-gitignore'); // never touch .gitignore (no prompt)
// Surgical mode: refresh ONLY the kit-owned .gitignore block (e.g. a new GITIGNORE_PATTERNS entry
// shipped upstream) without touching .claude/.kiro/context/openspec/etc. Doesn't require --force —
// a full re-init's ~128-file recopy is unrelated blast radius for what is a one-line pattern change.
const GITIGNORE_ONLY = flags.has('--gitignore-only');
// Standalone mode: write the kit's PERSONAL-layer ignore block to the machine-level git ignore file
// (core.excludesFile, default ~/.config/git/ignore) instead of any repo's committed .gitignore.
// One write covers every repo on the machine (current AND future clones), every branch, every
// worktree — and can never reach a remote. See GLOBAL_IGNORE_PATTERNS for what/why.
const GLOBAL_IGNORE = flags.has('--global-ignore');
// Set up a LINKED git worktree (`git worktree add`) so it matches the main checkout deterministically.
// Needed because everything the kit owns is gitignored — `.kiro/`, `.claude/`, `context/`, `memory/`,
// the root config, `openspec/config.yaml` — so `git worktree add` brings across NONE of it. Until now
// the only instruction was a prose line in SKILL.md telling the orchestrator to "mkdir or symlink"
// some of it, re-improvised by an LLM per worktree; the observed result was five worktrees of one
// project in five different states, two of them missing `openspec/config.yaml` (hence the kit's own
// artifact rules) entirely. See WORKTREE_LINK / WORKTREE_SEED for what is shared vs copied and why.
const WORKTREE = flags.has('--worktree');

// Text extensions that get placeholder substitution
const TEXT_EXT = /\.(md|json|txt|ts|js|mjs|py|yaml|yml)$/i;
const PLACEHOLDERS = [
  { key: 'PROJECT_TITLE', prompt: 'Project title (human-readable, e.g. "Acme Billing API")', def: '' },
  { key: 'LEGACY_REF_PATH', prompt: 'Legacy/reference source path (or N/A)', def: 'N/A' },
];

function log(s) { stdout.write(s + '\n'); }
function die(s) { stdout.write('✗ ' + s + '\n'); exit(1); }

function walk(dir, base = dir, out = []) {
  if (!existsSync(dir)) return out;
  for (const name of readdirSync(dir)) {
    if (name === '__pycache__' || name === '.DS_Store' || name.endsWith('.pyc')) continue;
    const full = join(dir, name);
    const st = statSync(full);
    if (st.isDirectory()) walk(full, base, out);
    else out.push(relative(base, full));
  }
  return out;
}

function applyTokens(content, vals) {
  return content.replace(/\{\{([A-Z_]+)\}\}/g, (m, k) => (k in vals ? vals[k] : m));
}

// .claude/settings.json is the ONE kit-owned file that also carries USER config (enabledPlugins,
// env, model, statusLine, …) and user/skill-added permissions (e.g. /fewer-permission-prompts). A
// blind overwrite on --force would wipe those. Merge instead: the kit OWNS its security policy
// (hooks + its own permission entries + $schema) and wins there, but every user-owned top-level key
// is preserved and the permission lists are UNIONed so additions survive a kit upgrade.
function mergeClaudeSettings(kit, user) {
  const out = JSON.parse(JSON.stringify(kit)); // kit base: $schema, permissions, hooks
  // 1. Preserve user-owned top-level keys the kit template doesn't manage.
  for (const k of Object.keys(user || {})) if (!(k in out)) out[k] = user[k];
  // 2. permissions: union allow + deny so user/skill additions are kept (kit list stays first).
  const uni = (a = [], b = []) => [...new Set([...(a || []), ...(b || [])])];
  if (user && user.permissions) {
    out.permissions = out.permissions || {};
    out.permissions.allow = uni(out.permissions.allow, user.permissions.allow);
    out.permissions.deny = uni(out.permissions.deny, user.permissions.deny);
  }
  // 3. hooks: kit wins on the events it ships; keep any user-added event the kit doesn't define.
  if (user && user.hooks) {
    out.hooks = out.hooks || {};
    for (const ev of Object.keys(user.hooks)) if (!(ev in out.hooks)) out.hooks[ev] = user.hooks[ev];
  }
  return out;
}

const isContextMd = (rel) => /^context[\/\\][^\/\\]+\.md$/.test(rel);
// Project config that must be a SINGLE source shared by every platform (like openspec/memory/context):
// scaffolded once at the project root. Edit once, both targets see it; switching kiro↔claude never
// drifts or loses it.
const SHARED_ROOT_FILES = ['sdlc.config.json', 'pipelines.json'];
const isSharedRootFile = (rel) => SHARED_ROOT_FILES.includes(rel);

// Optional kit-owned .gitignore block (opt-in at init). Ignores what the kit regenerates on every
// `init --force` (the per-platform framework dirs + the root config files), PLUS two artifacts that
// are a real, reported source of cross-branch merge conflict:
//   - `memory/<role>/_index.md` — a derived digest, fully regenerable from the `{change-name}.md`
//     files' own `## ` headers (`init --force` backfills it — see `backfillMemoryIndex()`). It's the
//     one memory/ artifact every parallel branch/worktree appends to at the SAME path (unlike
//     `memory/<role>/{change-name}.md` — one unique file per change, never conflicts).
//   - `/context/` — by explicit user decision (not the default recommendation: this content is
//     hand-curated, NOT regenerable, so ignoring it trades "no merge conflict, ever" for "no git
//     history/shared source of truth for it either"). Parallel branches/worktrees that each run
//     onboarder/context-refresh independently were producing real, unresolvable content conflicts on
//     merge; the user judged that risk worse than losing version control on this one directory. Since
//     it's no longer git-tracked, every NEW worktree needs it symlinked in from the main checkout (see
//     `sdlc-orchestration-core` SKILL.md §New Change Setup) — a plain `git worktree add` will not
//     populate an untracked directory.
// `openspec/` and `docs/` are deliberately NOT listed — they hold hand-authored project knowledge /
// work products that SHOULD be committed and shared across branches/team members. Bounded by markers
// so re-init refreshes the block in place (never duplicates) and a user can delete the whole block to
// commit the kit instead.
const GI_BEGIN = '# >>> kiro-sdlc-kit >>>';
const GI_END = '# <<< kiro-sdlc-kit <<<';
// `.kiro/*` (contents) — NEVER `.kiro/` (the directory): ignoring the directory itself stops git
// from descending into it, which kills every `!` negation below it (even ones in a higher-precedence
// layer) and silently hides teammates' NEW `.kiro/specs/` docs — a real, observed data-loss near-miss.
// `!.kiro/specs/` re-opens the one subtree teams commit (legacy Kiro spec format, still in active use).
const GITIGNORE_PATTERNS = ['.claude/', '.kiro/*', '!.kiro/specs/', '.agents/', '.codex/', '.cursor/', '.sdlc/', '/sdlc.config.json', '/pipelines.json', '/context/'];

// PERSONAL-layer block for `--global-ignore` — written to the machine-level git ignore file, never
// to any repo. The "3-layer" rationale: a repo's .gitignore is version-controlled, so a kit block
// there either rots per-branch/worktree while uncommitted (rules vanish on checkout, permanent
// `M .gitignore`) or, once committed, imposes one dev's local-tool setup on the whole team. The
// global layer sidesteps both — and is intrinsically safe to adopt: ignore rules never affect
// files that are already tracked, so teammates' committed docs keep behaving exactly as before.
// Includes everything in GITIGNORE_PATTERNS plus the OpenSpec state ALLOWLIST: ignore everything
// inside a change dir, then re-open only the team deliverables — so every scratch/state file the
// pipeline invents later (_state.json, _handoff.md, run logs, playwright output…) is local
// automatically, with zero rule maintenance.
const GLOBAL_IGNORE_PATTERNS = [
  '# -- kit machinery (regenerated by kiro-sdlc-init --force) --',
  '.claude',                 // no trailing slash: matches a symlinked .claude too
  '.kiro/*',                 // contents, NOT the dir — keeps the negation below alive
  '!.kiro/specs/',           // team-committed Kiro spec docs stay visible
  '.agents/',
  '.sdlc/',                  // local SQLite session database and runtime state
  '.snapshots',              // kit-generated pre-write backups (regenerable)
  '/sdlc.config.json',
  '/pipelines.json',
  'memory/*/_index.md',
  '/context/',
  '',
  '# -- OpenSpec pipeline state: allowlist (ignore all, re-open team deliverables) --',
  '**/openspec/changes/*/*',
  '!**/openspec/changes/*/.openspec.yaml',
  '!**/openspec/changes/*/design.md',
  '!**/openspec/changes/*/proposal.md',
  '!**/openspec/changes/*/tasks.md',
  '!**/openspec/changes/*/openapi.yaml',
  '!**/openspec/changes/*/stride-threat-model.md',
  '!**/openspec/changes/*/specs/',
  '!**/openspec/changes/*/release/',
  '!**/openspec/changes/*/qa/',   // re-open the dir first — git skips ignored dirs entirely
  '**/openspec/changes/*/qa/*',
  '!**/openspec/changes/*/qa/testcases.xlsx',
  '!**/openspec/changes/*/qa/testcases.xls',
  '!**/openspec/changes/*/qa/testcase.xlsx',
  '!**/openspec/changes/*/qa/testcase.xls',
  '!**/openspec/changes/archive/**',  // archived changes are frozen history — keep fully tracked
  '/openspec/_cross-spec-context',
  '/openspec/config.yaml',
];
// Everything that lives ONCE at the project root — NO per-platform copy and NO symlink. Both
// platforms reach these via root-relative paths (Claude: `@../context/*` in CLAUDE.md + `./context`,
// `openspec/…`, `docs/…` via the Read tool/CWD; Kiro: `file://./<entry>` resources[] emitted by the
// mapper). Keeping the canonical copy at root — never inside a platform dir, never symlinked — means
// a single-platform install can't point at the other's path AND removing one platform never breaks
// the share. `docs` is the project doc workspace (intake writes ticket packages to
// docs/extra-docs/<ticket>-<slug>/; project docs live here too). On re-init, applyTarget() strips any
// stale <platform>/<name> symlink or migrated dir a PRIOR symlink-based install left behind.
const SHARED_ROOT_NAMES = ['context', 'docs', 'openspec', 'memory', ...SHARED_ROOT_FILES];

// Normalize a --target value ('kiro' | 'claude' | 'agy' | 'all' | 'both' | 'kiro,claude,agy') into a deduped list.
// Returns null when no value was given (caller decides: interactive menu vs. non-interactive default).
function parseTargetList(s) {
  if (s == null) return null;
  const v = String(s).trim().toLowerCase();
  if (v === '') return null;
  if (v === 'all') return ['agy', 'claude', 'codex', 'cursor', 'kiro'];
  if (v === 'both') return ['kiro', 'claude'];
  const parts = v.split(',').map((x) => x.trim()).filter(Boolean);
  for (const p of parts) {
    if (!KNOWN_TARGETS.includes(p)) {
      die(`unknown --target "${p}". Use one of: agy, claude, codex, cursor, kiro, all (or comma-separated).`);
    }
  }
  return KNOWN_TARGETS.filter((t) => parts.includes(t));
}

async function promptTarget(rl) {
  log('\n  Which platform(s) should this kit target?');
  log('    1) All 5 (Antigravity + Claude Code + Codex + Cursor + Kiro)   [default]');
  log('    2) Antigravity (agy) only');
  log('    3) Claude Code only');
  log('    4) OpenAI Codex only');
  log('    5) Cursor only');
  log('    6) Kiro IDE only');
  const ans = (await rl.question('  Choice [1]: ')).trim().toLowerCase();
  const map = {
    '': ['agy', 'claude', 'codex', 'cursor', 'kiro'],
    '1': ['agy', 'claude', 'codex', 'cursor', 'kiro'],
    'all': ['agy', 'claude', 'codex', 'cursor', 'kiro'],
    '2': ['agy'], 'agy': ['agy'], 'antigravity': ['agy'],
    '3': ['claude'], 'claude': ['claude'],
    '4': ['codex'], 'codex': ['codex'],
    '5': ['cursor'], 'cursor': ['cursor'],
    '6': ['kiro'], 'kiro': ['kiro'],
    'both': ['kiro', 'claude'],
  };
  const sel = map[ans];
  if (!sel) { log(`  (unrecognized "${ans}" — defaulting to All 5)`); return ['agy', 'claude', 'codex', 'cursor', 'kiro']; }
  return sel;
}

// Compile canonical agents from kit/canonical/agents.json into target-native files (zero prose duplication).
function compileCanonicalAgents(platform, outDir, platformVals) {
  const canonPath = join(CANONICAL_SRC, 'agents.json');
  if (!existsSync(canonPath)) return 0;
  const spec = JSON.parse(readFileSync(canonPath, 'utf8'));
  const agentsDir = join(outDir, 'agents');
  mkdirSync(agentsDir, { recursive: true });
  let count = 0;

  for (const ag of spec.agents || []) {
    const body = applyTokens((ag.body || []).join('\n'), platformVals);
    let content = '';
    if (platform === 'agy') {
      content = [
        '---',
        `name: ${ag.name}`,
        `description: ${JSON.stringify(ag.description)}`,
        'mainAgent: true',
        'model: inherit',
        `tools: [${(ag.agyTools || []).join(', ')}]`,
        '---',
        '',
        body,
        '',
      ].join('\n');
    } else if (platform === 'claude') {
      content = [
        '---',
        `name: ${ag.name}`,
        `description: ${JSON.stringify(ag.description)}`,
        `tools: ${ag.claudeTools}`,
        'model: inherit',
        '---',
        '',
        body,
        '',
      ].join('\n');
    } else {
      // codex, cursor, kiro markdown prompt body
      content = [
        '---',
        `name: ${ag.name}`,
        `description: ${JSON.stringify(ag.description)}`,
        '---',
        '',
        body,
        '',
      ].join('\n');
    }
    writeFileSync(join(agentsDir, `${ag.name}.md`), content);
    count++;
  }
  return count;
}

// Generate OpenAI Codex agents/openai.yaml metadata for every skill under .agents/skills/ (or .codex/skills/).
function compileCodexOpenaiYaml(targetDir) {
  const skillsDir = join(targetDir, 'skills');
  if (!existsSync(skillsDir)) return 0;
  const sideEffectSkills = new Set(['build-verify', 'sdlc-harness-forge', 'sprint-retro']);
  let count = 0;
  for (const name of readdirSync(skillsDir)) {
    const skDir = join(skillsDir, name);
    if (!existsSync(join(skDir, 'SKILL.md'))) continue;
    const agentsDir = join(skDir, 'agents');
    mkdirSync(agentsDir, { recursive: true });
    const allowImplicit = !sideEffectSkills.has(name);
    const yaml = [
      'interface:',
      `  display_name: "${name}"`,
      `  short_description: "SDLC Kit v3.0 ${name} workflow"`,
      'policy:',
      `  allow_implicit_invocation: ${allowImplicit ? 'true' : 'false'}`,
      'dependencies:',
      '  tools:',
      '    - type: "mcp"',
      '      value: "sdlc-context"',
      '',
    ].join('\n');
    writeFileSync(join(agentsDir, 'openai.yaml'), yaml);
    count++;
  }
  return count;
}

// Emit canonical root AGENTS.md (<=100 lines, <30 KiB) and .harness/ IR artifacts.
function scaffoldCanonicalRoot(vals) {
  const agentsSrc = join(CANONICAL_SRC, 'AGENTS.md');
  if (existsSync(agentsSrc)) {
    const out = applyTokens(readFileSync(agentsSrc, 'utf8'), { ...vals, PLATFORM_DIR: '.agents' });
    writeFileSync(join(TARGET, 'AGENTS.md'), out);
    log('  ✓ established canonical root AGENTS.md (<=100 lines, Xu & Wu precedence + compressed skill index)');
  }
  const harnessSrc = join(CANONICAL_SRC, 'harness');
  if (existsSync(harnessSrc)) {
    const harnessDst = join(TARGET, '.harness');
    let n = 0;
    for (const rel of walk(harnessSrc)) {
      const dst = join(harnessDst, rel);
      mkdirSync(dirname(dst), { recursive: true });
      const raw = readFileSync(join(harnessSrc, rel), 'utf8');
      writeFileSync(dst, applyTokens(raw, vals));
      n++;
    }
    log(`  ✓ established Canonical IR → ./.harness/ (${n} file(s): manifest.yaml, sandbox/policy.json, error-taxonomy.json)`);
  }
}

// Build the source map for one platform: shared/** overlaid by targets/<platform>/**.
// Returns { rel -> absoluteSourcePath }; the platform overlay wins on path collisions.
function buildSrcMap(platform) {
  // context/*.md is NOT copied per-platform: it's a single project-root ./context/ workspace
  // (like openspec/ and memory/), scaffolded once at root and read root-relative by each platform.
  // Excluding it here keeps it out of every platform's copy loop, manifest, and prune list.
  const shared = (rel) => isContextMd(rel) || isSharedRootFile(rel); // emitted once at root (no per-platform copy)
  const srcMap = new Map();
  for (const rel of walk(SHARED_SRC)) if (!shared(rel)) srcMap.set(rel, join(SHARED_SRC, rel));
  const overlay = join(TARGETS_SRC, platform);
  for (const rel of walk(overlay)) {
    if (shared(rel)) continue;
    if (platform === 'agy' && rel === 'GEMINI.md') continue; // emitted once at root ./GEMINI.md
    srcMap.set(rel, join(overlay, rel));
  }
  return srcMap;
}

// Compute the install plan for one platform without writing anything.
function computeTarget(platform) {
  const outDir = join(TARGET, TARGET_DIRS[platform]);
  const srcMap = buildSrcMap(platform);
  const files = [...srcMap.keys()].sort();
  const manifestPath = join(outDir, '.kit-manifest.json');

  // Read the previous install's manifest. Supports the legacy shape (a bare array of file paths)
  // and the current shape ({ kitVersion, files }) so older projects still upgrade cleanly.
  let prevVersion = null, prevFiles = [];
  if (existsSync(manifestPath)) {
    try {
      const m = JSON.parse(readFileSync(manifestPath, 'utf8'));
      if (Array.isArray(m)) prevFiles = m;
      else { prevFiles = m.files || []; prevVersion = m.kitVersion || null; }
    } catch { /* unreadable manifest — treat as a fresh install */ }
  }

  // Prune orphans on re-init: files the PREVIOUS kit version installed that this version no longer
  // ships. Manifest-driven, so user-added files (never in the manifest) are never touched, and
  // filled context is always preserved.
  const nowSet = new Set(files);
  const pruneList = prevFiles.filter((rel) => !nowSet.has(rel) && !isContextMd(rel) && existsSync(join(outDir, rel)));

  // Classify each shipped file (add / overwrite / preserve).
  const isFilled = (dst) => existsSync(dst) && !readFileSync(dst, 'utf8').includes('<!-- TODO');
  const plan = { add: [], overwrite: [], preserve: [] };
  for (const rel of files) {
    const dst = join(outDir, rel);
    if (isContextMd(rel) && isFilled(dst)) plan.preserve.push(rel);
    else if (existsSync(dst)) plan.overwrite.push(rel);
    else plan.add.push(rel);
  }

  return { platform, outDir, srcMap, files, manifestPath, prevVersion, prevFiles, pruneList, plan };
}

// Apply one platform's plan: prune, copy with token substitution, write manifest, then run the
// platform-specific post-steps (Kiro: tools/ + context-map wiring; both: strip stale shared-root links).
function applyTarget(ctx, vals) {
  const { platform, outDir, srcMap, files, manifestPath, prevVersion, pruneList } = ctx;
  const label = TARGET_DIRS[platform];
  // Per-platform token: shared sources reference platform paths via {{PLATFORM_DIR}} so one source
  // emits `.kiro/…` or `.claude/…` correctly for each target (e.g. executable paths in skill docs).
  const platformVals = { ...vals, PLATFORM_DIR: label };

  log(`\n  [${platform}] → ${label}/`);
  if (existsSync(manifestPath)) {
    if (prevVersion && prevVersion !== KIT_VERSION) log(`  ⬆ Upgrading kit ${prevVersion} → ${KIT_VERSION}`);
    else if (prevVersion === KIT_VERSION)           log(`  ↻ Reinstalling kit ${KIT_VERSION} (same version)`);
    else                                            log(`  ⬆ Upgrading kit (unversioned) → ${KIT_VERSION}`);
  }

  // Apply the prune.
  let pruned = 0;
  if (FORCE && pruneList.length) {
    const dirsTouched = new Set();
    for (const rel of pruneList) {
      const p = join(outDir, rel);
      if (existsSync(p)) { rmSync(p, { force: true }); pruned++; dirsTouched.add(dirname(p)); }
    }
    for (const d of dirsTouched) {
      try { if (existsSync(d) && readdirSync(d).length === 0) rmdirSync(d); } catch { /* keep */ }
    }
    if (pruned) log(`  ✓ pruned ${pruned} stale file(s) from the previous kit version`);
  }

  let copied = 0, tokened = 0, preserved = 0;
  for (const rel of files) {
    const src = srcMap.get(rel);
    const dst = join(outDir, rel);
    // Preserve human-filled context on re-init/upgrade: never clobber a context/*.md that no
    // longer has any `<!-- TODO` marker (i.e. the onboarder/user already filled it).
    if (isContextMd(rel) && existsSync(dst) && !readFileSync(dst, 'utf8').includes('<!-- TODO')) {
      preserved++;
      continue;
    }
    mkdirSync(dirname(dst), { recursive: true });
    if (platform === 'claude' && rel === 'settings.json') {
      // Compile OS Sandbox policy directly from Canonical IR (.harness/sandbox/policy.json)
      const kitJson = JSON.parse(applyTokens(readFileSync(src, 'utf8'), platformVals));
      const canonSandboxPath = join(CANONICAL_SRC, 'harness', 'sandbox', 'policy.json');
      if (existsSync(canonSandboxPath)) {
        try {
          const sp = JSON.parse(readFileSync(canonSandboxPath, 'utf8'));
          kitJson.sandbox = {
            enabled: sp.enabled !== false,
            failIfUnavailable: sp.failIfUnavailable !== false,
            allowUnsandboxedCommands: sp.allowUnsandboxedCommands === true,
            network: {
              allowedDomains: Array.isArray(sp.network?.allowedDomains) ? sp.network.allowedDomains : ['localhost', '127.0.0.1'],
            },
          };
        } catch { /* fallback to kitJson.sandbox */ }
      }
      if (existsSync(dst)) {
        // Merge rather than clobber: preserve user-added enabledPlugins/env/model/permissions.
        let userJson = {};
        try { userJson = JSON.parse(readFileSync(dst, 'utf8')); } catch { /* corrupt → kit wins */ }
        writeFileSync(dst, JSON.stringify(mergeClaudeSettings(kitJson, userJson), null, 2) + '\n');
        log('  ✓ merged settings.json (sandbox compiled from Canonical IR; user plugins/env/model kept)');
      } else {
        writeFileSync(dst, JSON.stringify(kitJson, null, 2) + '\n');
        log('  ✓ compiled settings.json (with Canonical IR OS sandbox policy)');
      }
      tokened++; copied++;
      continue;
    }
    if (TEXT_EXT.test(rel)) {
      let content = readFileSync(src, 'utf8');
      const before = content;
      content = applyTokens(content, platformVals);
      if (content !== before) tokened++;
      writeFileSync(dst, content);
    } else {
      copyFileSync(src, dst);
    }
    copied++;
  }
  log(`  ✓ copied ${copied} files (${tokened} with substitutions)` +
      (preserved ? `; preserved ${preserved} filled context file(s)` : ''));

  // Record the manifest of kit-managed files so the NEXT --force re-init can prune what this
  // version shipped but a future one drops. Sorted for stable diffs.
  writeFileSync(manifestPath, JSON.stringify({ kitVersion: KIT_VERSION, files: [...files].sort() }, null, 0) + '\n');

  // --- platform-specific post-steps ---
  // Copy the engine tools into <target>/tools/ so agents/commands/skills can re-run them in place.
  // The platform-aware tools (pipeline-guard, cpp-guard, context-check, apply-stack) resolve their
  // platform dir from their own install path, so the same source works under .kiro/tools/ and
  // .claude/tools/. context-map.mjs wires Kiro agent JSON resources[] — Kiro-only (apply-stack
  // skips the context-map merge/re-wire on Claude, where skills auto-load from .claude/skills/).
  // doctor.mjs validates Kiro agent JSON + resources[] + the context map; doctor-claude.mjs is its
  // Claude counterpart (validates CLAUDE.md @imports, commands/subagents, the Edit-tool invariant,
  // and settings.json hook/tool wiring) — each ships only to its own platform.
  // Hard Clean Baton v1 (Locked Decision D2): only lean v3 tools installed; prune legacy baton tools if present.
  const TOOLS_BY_PLATFORM = {
    kiro: ['context-map.mjs', 'context-check.mjs', 'doctor.mjs', 'apply-stack.mjs'],
    claude: ['context-check.mjs', 'doctor-claude.mjs', 'apply-stack.mjs'],
    agy: ['context-check.mjs', 'apply-stack.mjs'],
    codex: ['context-check.mjs', 'apply-stack.mjs'],
    cursor: ['context-check.mjs', 'apply-stack.mjs'],
  };
  const LEGACY_BATON_TOOLS = ['pipeline-guard.mjs', 'cpp-guard.mjs', 'state-set.mjs', 'state-schema.mjs', 'baton-compact.mjs'];
  for (const oldTool of LEGACY_BATON_TOOLS) {
    const oldPath = join(outDir, 'tools', oldTool);
    if (existsSync(oldPath)) {
      rmSync(oldPath, { force: true });
      log(`  ✓ pruned legacy Baton v1 tool ${label}/tools/${oldTool}`);
    }
  }
  for (const tool of TOOLS_BY_PLATFORM[platform] || []) {
    const toolSrc = join(KIT_ROOT, 'bin', 'lib', tool);
    if (existsSync(toolSrc)) {
      const toolDst = join(outDir, 'tools', tool);
      mkdirSync(dirname(toolDst), { recursive: true });
      copyFileSync(toolSrc, toolDst);
      log(`  ✓ installed ${label}/tools/${tool}`);
    }
  }

  // Compile all 9 roles from Canonical IR (kit/canonical/agents.json) — eliminates manual prose drift.
  const compiledAgents = compileCanonicalAgents(platform, outDir, platformVals);
  if (compiledAgents) log(`  ✓ compiled ${compiledAgents} canonical agents → ${label}/agents/*.md`);

  if (platform === 'codex') {
    const yCount = compileCodexOpenaiYaml(outDir);
    if (yCount) log(`  ✓ generated ${yCount} Codex agents/openai.yaml policy file(s)`);
  }

  // Antigravity (agy): establish project root GEMINI.md for immediate auto-discovery
  if (platform === 'agy') {
    const geminiSrc = join(TARGETS_SRC, 'agy', 'GEMINI.md');
    if (existsSync(geminiSrc)) {
      const geminiDst = join(TARGET, 'GEMINI.md');
      const content = applyTokens(readFileSync(geminiSrc, 'utf8'), platformVals);
      writeFileSync(geminiDst, content);
      log(`  ✓ established root GEMINI.md for Antigravity`);
    }
  }
  // NOTE (kiro): context→agents wiring (applyContextMap) runs AFTER openspec init in main(),
  // because context-map.json lists `openspec` as a knowledgeBase that is only wired when
  // ./openspec exists (shared-root, checked at the project root — see isSharedRootKb in
  // context-map.mjs). Wiring here (before openspec) would drop that resource.

  // Strip any stale per-platform shared-root artifact a PRIOR (symlink-based) install left inside this
  // platform dir — symlink OR a real dir/file. The canonical copy now lives ONLY at the project root
  // (scaffoldRootContext/scaffoldRootConfig/main migrate + own it before applyTarget runs), and both
  // platforms reference it root-relative, so nothing per-platform should shadow it.
  for (const name of SHARED_ROOT_NAMES) {
    const p = join(outDir, name);
    try { lstatSync(p); } catch { continue; } // not present → nothing to clean
    try { rmSync(p, { recursive: true, force: true }); log(`  ✓ removed stale ${label}/${name} (now root-only)`); }
    catch (e) { log(`  ! could not remove ${label}/${name} (${e.code})`); }
  }

  return { copied, tokened, preserved, pruned };
}

// Migrate a prior install's REAL per-platform <name>/ dir (docs/, memory/) into the project root
// before applyTarget strips the per-platform copy — so no ticket package or memory baton is lost on
// the symlink→root-only upgrade. No-op when root already has it (root is canonical) or the
// per-platform entry is a symlink/absent. Merges file-by-file without overwriting an existing root file.
function migrateRealDirToRoot(name, targets) {
  const root = join(TARGET, name);
  for (const t of targets) {
    const p = join(TARGET, TARGET_DIRS[t], name);
    let real = false;
    try { real = !lstatSync(p).isSymbolicLink() && statSync(p).isDirectory(); } catch { continue; }
    if (!real) continue;
    mkdirSync(root, { recursive: true });
    for (const f of readdirSync(p)) {
      const dst = join(root, f);
      if (existsSync(dst)) continue; // root copy wins
      try { cpSync(join(p, f), dst, { recursive: true }); } catch { /* skip */ }
    }
    log(`  ✓ migrated existing ${TARGET_DIRS[t]}/${name} → ./${name}`);
  }
}

// Split a legacy SHARED file (every SDLC change appended a `## ` section to it) into one file per
// change under destDir/<change-name>.md. Every change runs on its own isolated branch, so a single
// shared file that every branch appends to is a guaranteed merge conflict the moment two changes are
// in flight at once — the fix is one file per change, never a shared path. No-op if srcPath is
// absent (already migrated, or a fresh install with nothing to migrate yet). The original is kept
// as `<file>.pre-migration-backup`, never deleted, so a mis-parsed edge case is one `cp` from
// recovery. `headerRe` must capture the change-name from the `## ` line (group 1).
function splitSharedFileIntoPerChange(srcPath, destDir, headerRe) {
  if (!existsSync(srcPath) || !statSync(srcPath).isFile()) return;
  const text = readFileSync(srcPath, 'utf8');
  const sections = [];
  let current = null;
  for (const line of text.split('\n')) {
    const m = line.match(headerRe);
    if (m) { if (current) sections.push(current); current = { changeName: m[1].trim().replace(/\s+/g, '-'), body: [line] }; }
    else if (current) current.body.push(line);
  }
  if (current) sections.push(current);
  if (sections.length === 0) return; // no '## ' section found — leave the file alone, don't guess

  const byChange = new Map();
  for (const s of sections) {
    const body = s.body.join('\n').replace(/\n+$/, '') + '\n';
    byChange.set(s.changeName, (byChange.get(s.changeName) || '') + body);
  }
  mkdirSync(destDir, { recursive: true });
  for (const [changeName, body] of byChange) {
    const destPath = join(destDir, `${changeName}.md`);
    const finalBody = existsSync(destPath) ? readFileSync(destPath, 'utf8').replace(/\n+$/, '') + '\n' + body : body;
    writeFileSync(destPath, finalBody);
  }
  // Never clobber a PRIOR backup — a stale session that keeps recreating the legacy flat file (its
  // agent defs only reload at session start, so it can keep writing the old path for a long time
  // after an upgrade) must not cause a second migration pass to overwrite the first backup's content.
  let backupPath = srcPath + '.pre-migration-backup';
  for (let n = 2; existsSync(backupPath); n++) backupPath = `${srcPath}.pre-migration-backup.${n}`;
  renameSync(srcPath, backupPath);
  log(`  ✓ migrated ${relative(TARGET, srcPath)} → ${byChange.size} per-change file(s) under ${relative(TARGET, destDir)}/ (original kept as ${relative(TARGET, backupPath)})`);
}

// One-time upgrade path: pre-per-change-fragment installs kept ONE shared memory/<role>.md and ONE
// openspec/_cross-spec-context.md that every change appended to. Split each into per-change files.
function migrateSharedMemoryAndCrossSpecToPerChange() {
  for (const role of ['analyst', 'architect', 'developer', 'qa']) {
    splitSharedFileIntoPerChange(
      join(TARGET, 'memory', `${role}.md`),
      join(TARGET, 'memory', role),
      /^##\s+\S+\s+—\s+([^:]+):/,
    );
  }
  splitSharedFileIntoPerChange(
    join(TARGET, 'openspec', '_cross-spec-context.md'),
    join(TARGET, 'openspec', '_cross-spec-context'),
    /^##\s+\S+\s+—\s+([^(]+)\(S3/,
  );
}

// Backfill memory/<role>/_index.md (the one-line-per-change digest roles read before opening any
// full fragment file — see sdlc-orchestration-core SKILL.md §Role-memory index) from EXISTING
// per-change fragment files, for projects upgrading from before this feature existed. Idempotent:
// only appends digest lines not already present, so re-running --force never duplicates entries.
// One line per `## ` section found (one per write-back round) — agents write new lines themselves
// going forward; this only seeds history that predates the feature.
function backfillMemoryIndex() {
  const headerRe = /^##\s+(\S+)\s+—\s+[^:]+:\s*(.+?)\s*$/;
  for (const role of ['analyst', 'architect', 'developer', 'qa']) {
    const dir = join(TARGET, 'memory', role);
    if (!existsSync(dir) || !statSync(dir).isDirectory()) continue;
    const indexPath = join(dir, '_index.md');
    const existing = existsSync(indexPath) ? readFileSync(indexPath, 'utf8') : '';
    const seen = new Set(existing.split('\n').map((l) => l.trim()).filter(Boolean));
    const newLines = [];
    for (const f of readdirSync(dir)) {
      if (f === '_index.md' || !f.endsWith('.md')) continue;
      const changeName = f.slice(0, -3);
      for (const line of readFileSync(join(dir, f), 'utf8').split('\n')) {
        const m = line.match(headerRe);
        if (!m) continue;
        const entry = `- ${changeName} (${m[1]}): ${m[2]}`;
        if (!seen.has(entry)) { newLines.push(entry); seen.add(entry); }
      }
    }
    if (!newLines.length) continue;
    const finalText = existing.trim()
      ? existing.replace(/\n+$/, '') + '\n' + newLines.join('\n') + '\n'
      : newLines.join('\n') + '\n';
    writeFileSync(indexPath, finalText);
    log(`  ✓ backfilled ${relative(TARGET, indexPath)} · ${newLines.length} entr${newLines.length === 1 ? 'y' : 'ies'}`);
  }
}

// Establish the single project-root ./context/ workspace (canonical, root-only — both platforms read
// it root-relative, no symlink). Migrates a prior install's filled per-platform context into root
// first, then scaffolds templates (preserving any already-filled file). Runs once for all targets.
function scaffoldRootContext(targets, vals) {
  const rootCtx = join(TARGET, 'context');
  // In a linked worktree, context/ belongs to the main checkout — either as the symlink setupWorktree
  // just made (scaffolding through it would write templates into ANOTHER directory) or as real content
  // setupWorktree refused to replace (scaffolding on top would bury the very files the user has to
  // review). Both cases: hands off.
  if (WORKTREE) { log('  ✓ context → owned by the main checkout (not scaffolded here)'); return; }
  // Migration: no root ./context yet, but an older install has a REAL <platform>/context dir →
  // copy its (possibly filled) files to root before applyTarget strips that per-platform dir.
  if (!existsSync(rootCtx)) {
    for (const t of targets) {
      const pCtx = join(TARGET, TARGET_DIRS[t], 'context');
      let real = false;
      try { real = !lstatSync(pCtx).isSymbolicLink(); } catch { /* absent */ }
      if (real) {
        mkdirSync(rootCtx, { recursive: true });
        for (const f of readdirSync(pCtx)) {
          const s = join(pCtx, f);
          try { if (statSync(s).isFile()) copyFileSync(s, join(rootCtx, f)); } catch { /* skip */ }
        }
        log(`  ✓ migrated existing ${TARGET_DIRS[t]}/context → ./context`);
        break;
      }
    }
  }
  const srcDir = join(SHARED_SRC, 'context');
  if (!existsSync(srcDir)) return;
  mkdirSync(rootCtx, { recursive: true });
  let scaffolded = 0, preserved = 0;
  for (const f of readdirSync(srcDir)) {
    const dst = join(rootCtx, f);
    if (existsSync(dst) && !readFileSync(dst, 'utf8').includes('<!-- TODO')) { preserved++; continue; }
    writeFileSync(dst, applyTokens(readFileSync(join(srcDir, f), 'utf8'), vals));
    scaffolded++;
  }
  log(`  ✓ context → ./context (${scaffolded} scaffolded, ${preserved} preserved filled)`);
}

// Scaffold the shared project-config files (sdlc.config.json, pipelines.json) ONCE at the project
// root; both platforms read them root-relative (no per-platform copy/symlink). Kit-owned → regenerated
// from the single kit source ("cùng 1 mẹ") on every init, so the two platforms can never drift.
function scaffoldRootConfig(vals) {
  let n = 0;
  for (const f of SHARED_ROOT_FILES) {
    const src = join(SHARED_SRC, f);
    if (!existsSync(src)) continue;
    const dst = join(TARGET, f);
    let out = applyTokens(readFileSync(src, 'utf8'), vals);
    // sdlc.config.json is kit-owned and regenerated here EXCEPT the user-owned `paths` key (per-project
    // code/test roots the write-fence reads). Carry a project's declared roots over the fresh template
    // so a --force redeploy never wipes them. Only re-serialize when roots are actually present, so the
    // common case keeps the template's exact formatting.
    if (f === 'sdlc.config.json' && existsSync(dst)) {
      try {
        const prev = JSON.parse(readFileSync(dst, 'utf8'));
        const p = prev && prev.paths;
        const hasRoots = p && ((Array.isArray(p.code_roots) && p.code_roots.length) ||
                               (Array.isArray(p.test_roots) && p.test_roots.length));
        if (hasRoots) {
          const tmpl = JSON.parse(out);
          tmpl.paths = p;
          out = JSON.stringify(tmpl, null, 2) + '\n';
          log(`  ✓ preserved sdlc.config.json paths.{code_roots,test_roots} across --force`);
        }
      } catch { /* non-JSON on either side → fall back to the freshly-templated output */ }
    }
    writeFileSync(dst, out);
    n++;
  }
  if (n) log(`  ✓ config → ./{${SHARED_ROOT_FILES.join(', ')}} (shared root, read root-relative by each platform)`);
}

// Copy SDLC executables (sdlc-ctx, sdlc-mcp, sdlc-setup, sdlc-demo) into TARGET/bin/
// and trigger automatic environment verification + SQLite database initialization.
function scaffoldBinariesAndEngine(targets) {
  const targetBinDir = join(TARGET, 'bin');
  mkdirSync(targetBinDir, { recursive: true });

  const binaries = [
    'sdlc-ctx', 'sdlc-mcp', 'sdlc-setup', 'sdlc-demo',
    'sdlc-test-run', 'sdlc-doctor', 'sdlc-forensics',
    'sdlc-doc-garden', 'sdlc-skillscan', 'sdlc-unhobble',
  ];
  let installed = 0;
  for (const b of binaries) {
    const src = join(KIT_ROOT, 'bin', b);
    const dst = join(targetBinDir, b);
    if (src !== dst && existsSync(src)) {
      copyFileSync(src, dst);
      try { chmodSync(dst, 0o755); } catch { /* ignore on windows */ }
      installed++;
    } else if (existsSync(src)) {
      try { chmodSync(src, 0o755); } catch { /* ignore on windows */ }
      installed++;
    }
  }
  log(`  ✓ executables → ./bin/{${binaries.join(', ')}} (${installed} installed, executable)`);

  // Run bin/sdlc-setup to verify environment, initialize .sdlc/session.db and register MCP
  try {
    const setupDst = join(targetBinDir, 'sdlc-setup');
    if (existsSync(setupDst)) {
      log('\n  Running SDLC Context Engine verification & MCP setup:');
      execSync(`python3 "${setupDst}"`, { cwd: TARGET, stdio: 'inherit' });
    }
  } catch (e) {
    log(`  ! note: automatic setup helper exited: ${e.message}`);
    log('    You can run `python3 bin/sdlc-setup` anytime to configure your IDE MCP integration.');
  }
}

// --- linked-worktree setup ------------------------------------------------------------------
// Two categories, split by "what happens if this exists twice":
//
//   WORKTREE_LINK — SYMLINKED to the main checkout. Hand-curated, accumulated content that is NOT
//   regenerable: `context/` (the onboarder's project knowledge) and `memory/` (per-change learnings).
//   A second copy immediately diverges, and since neither is git-tracked there is no merge to
//   reconcile them — one branch's learnings would simply be invisible to the next. One live copy,
//   every worktree reading it, is the only state that stays true.
//
//   WORKTREE_SEED — COPIED ONCE from the main checkout, then owned by the worktree. These are
//   kit-generated and deterministic, so a per-worktree copy is safe; we seed rather than scaffold
//   only to carry the USER-owned parts across (`sdlc.config.json`'s `paths.{code_roots,test_roots}`,
//   which the write-fence reads — a fresh worktree scaffolded from the template would silently get
//   empty roots — and whatever project-specific openspec config sits outside the kit's rules block).
//   After seeding, the normal install path regenerates the kit-owned portions as usual.
//
// Deliberately NOT handled: `openspec/changes/**`. The baton is the state of ONE pipeline on ONE
// branch; sharing or copying it across worktrees is how two changes end up overwriting each other.
const WORKTREE_LINK = ['context', 'memory'];
const WORKTREE_SEED = ['sdlc.config.json', join('openspec', 'config.yaml')];

// Absolute path of the main checkout when TARGET is a LINKED worktree, else null. `--git-common-dir`
// is the shared `.git` of the whole repo; in a linked worktree it differs from that worktree's own
// `--git-dir` (which is `<main>/.git/worktrees/<name>`), and that difference is the detection.
function resolveMainWorktree() {
  const git = (a) => execSync(`git rev-parse --path-format=absolute ${a}`,
    { cwd: TARGET, stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim();
  let common, own;
  try { common = git('--git-common-dir'); own = git('--git-dir'); }
  catch { return null; } // not a git repo, or git < 2.31 (no --path-format)
  if (!common || common === own) return null; // main worktree, not a linked one
  const main = dirname(common);
  try { return statSync(main).isDirectory() ? main : null; } catch { return null; }
}

// Report-only classification of what's already at `rel`, so the caller never has to guess whether
// overwriting is safe.
function inspectPath(p) {
  let st;
  try { st = lstatSync(p); } catch { return { kind: 'absent' }; }
  if (st.isSymbolicLink()) {
    let to = null;
    try { to = realpathSync(p); } catch { /* dangling */ }
    return { kind: 'link', to, raw: readlinkSync(p) };
  }
  if (st.isDirectory()) {
    let n = 0;
    try { n = readdirSync(p).length; } catch { /* unreadable */ }
    return { kind: 'dir', entries: n };
  }
  return { kind: 'file', size: st.size };
}

// Make TARGET (a linked worktree) match the main checkout. Idempotent, and never destructive: a real
// file or non-empty directory already sitting where a symlink belongs is REPORTED, not replaced —
// that content is the user's and only they know whether it should be merged into main or discarded.
function setupWorktree(mainDir) {
  log(`  Linked worktree of : ${mainDir}`);
  const rows = [];
  for (const rel of WORKTREE_LINK) {
    const dst = join(TARGET, rel), src = join(mainDir, rel);
    const cur = inspectPath(dst);
    if (!existsSync(src)) { rows.push([rel, `skip — main has no ${rel}/`]); continue; }
    if (cur.kind === 'link') {
      const ok = cur.to === realpathSync(src);
      rows.push([rel, ok ? 'link → main (already)' : `! link points elsewhere: ${cur.raw}`]);
      continue;
    }
    if (cur.kind === 'dir' && cur.entries > 0) {
      rows.push([rel, `! real dir with ${cur.entries} entr${cur.entries === 1 ? 'y' : 'ies'} — left alone`]);
      continue;
    }
    if (cur.kind === 'file') { rows.push([rel, '! a real FILE is in the way — left alone']); continue; }
    if (cur.kind === 'dir') rmdirSync(dst); // empty → safe to replace with the link
    symlinkSync(src, dst);
    rows.push([rel, 'linked → main']);
  }
  for (const rel of WORKTREE_SEED) {
    const dst = join(TARGET, rel), src = join(mainDir, rel);
    if (existsSync(dst)) { rows.push([rel, 'kept (worktree already has it)']); continue; }
    if (!existsSync(src)) { rows.push([rel, 'skip — main has none either']); continue; }
    mkdirSync(dirname(dst), { recursive: true });
    copyFileSync(src, dst);
    rows.push([rel, 'seeded from main']);
  }
  const w = Math.max(...rows.map(([r]) => r.length));
  for (const [r, s] of rows) log(`    ${r.padEnd(w)}  ${s}`);
  const stuck = rows.filter(([, s]) => s.startsWith('!'));
  if (stuck.length) {
    log('  ! Nothing above marked "!" was touched. Each is real content this tool will not judge:');
    log(`    move what matters into ${mainDir}/<name>, delete the leftover here, then re-run.`);
  }
}

// Idempotently maintain the kit-owned block in the project's .gitignore. An existing block is
// rewritten IN PLACE (same position, byte-for-byte identical surroundings — see below); only a
// first install appends. Everything outside the markers is left untouched; delete the whole block
// to commit the kit instead.
//
// In-place matters because .gitignore is version-controlled and shared. The earlier implementation
// stripped the block and re-appended it at EOF, which silently relocated every user line that sat
// AFTER the block (and trimmed their trailing whitespace) — producing a `M .gitignore` whose diff
// was pure reshuffling. On a repo whose own rules DEPEND on order (`!` negations only win when they
// follow the pattern they override) that reshuffle is not merely noisy, it can change behaviour.
function updateGitignore() {
  const giPath = join(TARGET, '.gitignore');
  let body = '', existed = false;
  try { body = readFileSync(giPath, 'utf8'); existed = true; } catch { /* no .gitignore yet */ }
  const block = [
    GI_BEGIN,
    '# Kit-owned: regenerated by `kiro-sdlc-init --force`. Delete this block to commit the kit.',
    '# (openspec/, docs/, memory/ are intentionally NOT ignored — commit those. Two exceptions:',
    '# memory/*/_index.md is a regenerable digest that collides across parallel branches; /context/',
    '# is ignored by explicit project choice — symlink it into new worktrees, see SKILL.md.',
    '# .kiro/* ignores kit machinery CONTENTS while !.kiro/specs/ keeps team-committed specs',
    '# visible — never collapse to `.kiro/`: git would stop descending and the negation dies.)',
    ...GITIGNORE_PATTERNS,
    GI_END,
  ].join('\n');
  const si = body.indexOf(GI_BEGIN);
  const ei = body.indexOf(GI_END, si + GI_BEGIN.length);
  let next, where;
  if (si !== -1 && ei !== -1) {
    // Rewrite in place. A duplicate block (only reachable from a hand-edit) is dropped: strip any
    // further marker pairs from the tail, so the file still converges on exactly one.
    const tail = body.slice(ei + GI_END.length)
      .replace(new RegExp(`\\n*${GI_BEGIN}[\\s\\S]*?${GI_END}`, 'g'), '');
    next = body.slice(0, si) + block + tail;
    // Only when the block is the last thing in the file do we own the final byte; anywhere else the
    // tail is the user's and stays byte-for-byte, missing newline included.
    if (!tail) next += '\n';
    where = 'refreshed';
  } else {
    // First install: append. Normalising trailing whitespace is safe here — there is no prior block,
    // so this write happens once and cannot become recurring churn.
    const head = body.replace(/\s*$/, '');
    next = head + (head ? '\n\n' : '') + block + '\n';
    where = existed ? 'appended to' : 'created';
  }
  if (next === body) log('  ✓ .gitignore kit block already up to date');
  else {
    writeFileSync(giPath, next);
    log(`  ✓ ${where} .gitignore (kit block: ${GITIGNORE_PATTERNS.join(', ')})`);
  }
  warnKiroDirShadow(next);
}

// A project line that excludes the `.kiro` DIRECTORY (rather than its contents) silently defeats the
// kit's `!.kiro/specs/` — git never descends into an excluded directory, so no later negation, in any
// precedence layer, can re-include anything under it. Already-tracked specs keep working (ignore rules
// never apply to tracked files), so the damage is invisible until a teammate adds a NEW spec file and
// `git status` simply never mentions it.
//
// We only WARN. The offending line lives outside the markers — it is the project's, often deliberate,
// and rewriting other people's rules is exactly the kind of surprise a tool should not spring on a
// shared, version-controlled file. Print the line number and the one-character fix; let a human decide.
// Position-independent on purpose: an excluded directory is unreachable no matter where the negation
// sits, so a `.kiro/` BELOW the kit block is just as fatal as one above it. The kit's own `.kiro/*`
// never matches here — it names the contents, not the directory.
function warnKiroDirShadow(text) {
  const hits = text.split('\n')
    .map((l, i) => ({ n: i + 1, raw: l.trim() }))
    .filter(({ raw }) => /^\/?\.kiro\/?$/.test(raw));
  if (!hits.length) return;
  log('  ! .gitignore excludes the .kiro DIRECTORY above the kit block — `!.kiro/specs/` cannot work:');
  for (const h of hits) log(`      line ${h.n}: ${h.raw}`);
  log('    git stops descending into an excluded directory, so NEW .kiro/specs/ files teammates add');
  log('    will never show up in `git status` (already-committed ones are unaffected).');
  log('    Fix by hand — the kit will not touch a line outside its own markers:');
  log(`      ${hits[0].raw}  →  ${hits[0].raw.replace(/\/?$/, '/*')}`);
}

// Where git reads the machine-level ignore file: explicit core.excludesFile wins; otherwise git's
// documented default $XDG_CONFIG_HOME/git/ignore (falling back to ~/.config/git/ignore).
function resolveGlobalIgnorePath() {
  try {
    const p = execSync('git config --global --get core.excludesFile', { stdio: ['ignore', 'pipe', 'ignore'] })
      .toString().trim();
    if (p) return p.replace(/^~(?=$|[\/\\])/, homedir());
  } catch { /* unset → git default below */ }
  return join(env.XDG_CONFIG_HOME || join(homedir(), '.config'), 'git', 'ignore');
}

// Idempotently maintain the kit-owned block in the MACHINE-level git ignore file (same marker
// strategy as updateGitignore, different file). Everything outside the markers is left untouched.
function updateGlobalIgnore() {
  const giPath = resolveGlobalIgnorePath();
  let body = '', existed = false;
  try { body = readFileSync(giPath, 'utf8'); existed = true; } catch { /* no file yet */ }
  const re = new RegExp(`\\n*${GI_BEGIN}[\\s\\S]*?${GI_END}\\n?`, 'g');
  const stripped = body.replace(re, '');
  const block = [
    GI_BEGIN,
    '# Kit-owned PERSONAL layer: refresh with `kiro-sdlc-init --global-ignore`. Applies to every',
    '# repo on this machine (all branches/worktrees/future clones); never committed, never on a',
    '# remote. Ignore rules do NOT affect already-tracked files, so teammates\' committed docs',
    '# (.kiro/specs/, existing openspec deliverables) keep behaving exactly as before.',
    ...GLOBAL_IGNORE_PATTERNS,
    GI_END,
  ].join('\n');
  const next = stripped.replace(/\s*$/, '') + (stripped.trim() ? '\n\n' : '') + block + '\n';
  if (next === body) { log(`  ✓ global ignore block already up to date (${giPath})`); return; }
  mkdirSync(dirname(giPath), { recursive: true });
  writeFileSync(giPath, next);
  log(`  ✓ ${existed ? 'updated' : 'created'} ${giPath} (kit personal-layer block)`);
  log('    • Covers every repo on this machine — you can now answer "n" to the per-repo .gitignore');
  log('      question at init (or pass --no-gitignore) and keep team .gitignore files untouched.');
  log('    • Ignore never affects tracked files. If a repo already TRACKS kit machinery, untrack it');
  log('      selectively (never sweep team docs): git ls-files .claude .kiro | review first, then');
  log('      git rm -r --cached .claude — but keep .kiro/specs/ and any team-committed files.');
}

function printNextSteps(targets, hasOpenspec) {
  log('\n  Done. Next steps:');
  if (targets.includes('kiro')) {
    log('   [kiro] Open the project in Kiro:');
    log('     • agents: ctrl+0 sdlc-full · ctrl+5 sdlc-fast · ctrl+1..4 (analyst/architect/developer/qa) · ctrl+6 intake · ctrl+7 context-refresh · ctrl+9 onboarder');
    log('     • After any kit update, run "Developer: Reload Window" (Ctrl+R) so Kiro reloads agent defs + hooks.');
    log('     • Run the ONBOARDER (ctrl+9) first: fills ./context/*.md (shared root, read by both platforms), mirrors into openspec/config.yaml, re-wires context.');
    log('     • Before a work item, run INTAKE (ctrl+6): pulls a Redmine ticket + its Figma UI into docs/extra-docs/<ticket_id>-<slug>/ so the analyst starts with full context.');
    log('     • When context drifts (new stack/docs over many features), run CONTEXT-REFRESH (ctrl+7) to re-sync ./context/*.md + re-wire.');
  }
  if (targets.includes('claude')) {
    log('   [claude] Open the project in Claude Code:');
    log('     • Orchestrator (main session): /sdlc-full <slug> ticket <id> · /sdlc-fast bugfix <slug>');
    log('     • Role subagents (.claude/agents/): analyst · architect · developer · qa · onboarder · intake · context-refresh');
    log('     • Run the onboarder first on a new project: it fills ./context/*.md (shared root, read by both platforms) + mirrors openspec/config.yaml.');
    log('     • Before a work item: /intake <slug> <ticket-id> pulls a Redmine ticket + its Figma UI into docs/extra-docs/<ticket_id>-<slug>/ for the analyst. /context-refresh re-syncs context when it drifts.');
    log('     • Security: only the developer subagent writes code — enforced by the agent_type-keyed PreToolUse hooks in .claude/settings.json.');
    log('     • New/changed agents, commands, settings & hooks take effect on the NEXT session (or /agents reload) — not mid-session.');
  }
  if (targets.includes('agy')) {
    log('   [agy] Open the project in Antigravity (agy):');
    log('     • Master rules: ./GEMINI.md at root (auto-discovered on session start)');
    log('     • MCP Integration: configure ~/.gemini/config/mcp_config.json to point to bin/sdlc-mcp');
    log('     • Fast CLI: bin/sdlc-ctx change init · bin/sdlc-ctx task inspect-work-context');
    log('     • Subagents (.agents/agents/): analyst · architect · developer · qa · onboarder · intake');
    log('     • Progressive Skills (.agents/skills/): 6 lean SDLC skills automatically available on-demand');
    log('     • Interactive Gates: orchestrator prompts via ask_question at SPEC LOCK, ARCH LOCK, BUILD, QA');
  }
  log('   • Start work: drive the OpenSpec lifecycle (propose → apply → archive) in openspec/changes/.');
  if (!hasOpenspec) log('   ⚠ Install the openspec CLI first (see warning above) — the workspace needs it.\n');
  else log('');
}

async function main() {
  log('\n  kiro-sdlc-kit — init\n  ' + '─'.repeat(40));
  if (!existsSync(SHARED_SRC)) die(`kit payload not found at ${SHARED_SRC}`);

  if (GLOBAL_IGNORE) {
    updateGlobalIgnore();
    if (!GITIGNORE_ONLY) exit(0);
  }

  if (GITIGNORE_ONLY) {
    if (NO_GITIGNORE) die('--gitignore-only and --no-gitignore contradict each other');
    log(`  Target project : ${TARGET}`);
    updateGitignore();
    exit(0);
  }

  // Fail loudly on non-interactive (piped/non-TTY) stdin instead of the old silent no-op.
  if (!CHECK && !YES && !stdin.isTTY && TITLE === null) {
    die('non-interactive (piped) stdin and neither --title nor --yes was given.\n' +
        '    Re-run in a real terminal, or pass --title "Project Name" (optionally with --yes for other defaults).\n' +
        '    Nothing was changed.');
  }

  const canPrompt = stdin.isTTY && !YES && !CHECK;
  const rl = canPrompt ? createInterface({ input: stdin, output: stdout }) : null;

  // --- resolve target platform(s) ---
  let targets = parseTargetList(TARGET_OPT);
  if (!targets) {
    // No --target given. Interactive → menu (default Both). Non-interactive → kiro (zero behavior
    // change for existing scripted installs; see MIGRATION.md §7 Q1).
    targets = rl ? await promptTarget(rl) : ['kiro'];
  }

  log(`  Target project : ${TARGET}`);
  log(`  Platform(s)    : ${targets.map((t) => TARGET_DIRS[t]).join(', ')}`);

  // A linked worktree needs the shared workspace wired to the main checkout BEFORE anything
  // scaffolds a second copy of it into this directory.
  let mainWorktree = null;
  if (WORKTREE) {
    mainWorktree = resolveMainWorktree();
    if (!mainWorktree) {
      if (rl) rl.close();
      die(`--worktree, but ${TARGET} is not a linked git worktree (it is the main checkout, or not a\n` +
          '    git repo at all). Run plain `init` here; use --worktree only in a directory created by\n' +
          '    `git worktree add`.');
    }
  }

  // Guard: refuse to clobber an existing kit install per target unless --force/--check.
  for (const t of targets) {
    const outDir = join(TARGET, TARGET_DIRS[t]);
    const existing = ['agents', 'skills', 'steering'].filter((d) => existsSync(join(outDir, d)));
    if (existing.length && !FORCE && !CHECK) {
      if (rl) rl.close();
      die(`${TARGET_DIRS[t]} already has [${existing.join(', ')}]. Re-run with --force to overwrite kit files ` +
          `(your specs/, memory/, and already-filled context/*.md are preserved).`);
    }
  }

  // Collect placeholder values. --title sets PROJECT_TITLE up front; only prompt when we have a TTY.
  const vals = { PROJECT_TITLE: TITLE ?? '', LEGACY_REF_PATH: 'N/A' };
  if (rl) {
    for (const p of PLACEHOLDERS) {
      if (p.key === 'PROJECT_TITLE' && TITLE !== null) continue; // already provided via --title
      const ans = (await rl.question(`  ${p.prompt}${p.def ? ` [${p.def}]` : ''}: `)).trim();
      vals[p.key] = ans || p.def;
    }
  }
  // Resolve whether to manage the project's .gitignore (kit-owned framework + config block).
  // Precedence: --no-gitignore < --gitignore < interactive prompt (default yes) < non-interactive default (yes).
  let doGitignore;
  if (NO_GITIGNORE) doGitignore = false;
  else if (GITIGNORE) doGitignore = true;
  // A worktree's .gitignore is the branch's tracked file — the main checkout already owns that block,
  // and rewriting it here just plants a stray diff on a feature branch. Opt back in with --gitignore.
  else if (WORKTREE) doGitignore = false;
  else if (rl) {
    const ans = (await rl.question('  Add kit files (.claude/, .kiro/, sdlc.config.json, pipelines.json) to .gitignore? [Y/n]: ')).trim().toLowerCase();
    doGitignore = !(ans === 'n' || ans === 'no');
  } else doGitignore = true; // non-interactive (--yes / --title) → default yes; pass --no-gitignore to skip

  if (rl) rl.close();
  if (!vals.PROJECT_TITLE) vals.PROJECT_TITLE = 'My Project';

  // Compute plans for all selected targets up front.
  const ctxs = targets.map(computeTarget);

  // --check / --dry-run: print every target's plan and exit WITHOUT writing anything.
  if (CHECK) {
    const sample = (arr, n = 8) =>
      (arr.length ? '\n' + arr.slice(0, n).map((r) => `        ${r}`).join('\n') : '') +
      (arr.length > n ? `\n        …and ${arr.length - n} more` : '');
    log('\n  Dry-run plan (no files written):');
    for (const c of ctxs) {
      log(`\n  [${c.platform}] → ${TARGET_DIRS[c.platform]}/`);
      log(`    + add       ${c.plan.add.length}${sample(c.plan.add)}`);
      log(`    ~ overwrite ${c.plan.overwrite.length} (kit-owned; your edits to these are replaced)${sample(c.plan.overwrite)}`);
      log(`    - prune     ${c.pruneList.length} stale file(s) from the previous version${sample(c.pruneList)}`);
      log(`    ⌫ strip     stale per-platform ${TARGET_DIRS[c.platform]}/{${SHARED_ROOT_NAMES.join(', ')}} (symlink or dir) — these are now root-only`);
    }
    log(`\n  ${doGitignore ? '✎ gitignore  add/refresh kit block → ' + GITIGNORE_PATTERNS.join(', ') : '· gitignore  left untouched (--no-gitignore)'}`);
    log('    + executables ./bin/{sdlc-ctx, sdlc-mcp, sdlc-setup, sdlc-demo}');
    log(`\n  (shared workspace + config — ./{${SHARED_ROOT_NAMES.join(', ')}} — live ONCE at the project root, no symlink; both platforms reference them root-relative.`);
    log('   openspec init, tools, the root ./context + ./{sdlc.config,pipelines}.json scaffold, and the context→agents mapper also run on apply.)');
    log('  Re-run without --check (add --force on an existing install) to apply.\n');
    exit(0);
  }

  // Establish the shared project-root workspace FIRST (canonical, root-only — no symlink), so the
  // per-platform strip in applyTarget never discards data: scaffold ./context/ (migrating any older
  // real per-platform context dir), then migrate any older real per-platform docs/memory to root.
  if (mainWorktree) setupWorktree(mainWorktree);
  scaffoldCanonicalRoot(vals);
  scaffoldRootContext(targets, vals);
  scaffoldRootConfig(vals);
  migrateRealDirToRoot('docs', targets);
  { const d = join(TARGET, 'docs'); if (!existsSync(d)) { mkdirSync(d, { recursive: true }); log('  ✓ created docs/ (shared root)'); } }

  // Apply each target.
  for (const c of ctxs) applyTarget(c, vals);

  // Optionally manage the project's .gitignore (kit-owned framework + config block).
  if (doGitignore) updateGitignore();

  // Install SDLC Context Engine & v3 Harness executables into ./bin/ and initialize SQLite DB + MCP
  scaffoldBinariesAndEngine(targets);

  // Wire context → each Kiro agent's resources[] from .kiro/context-map.json.
  for (const c of ctxs) {
    if (c.platform !== 'kiro') continue;
    log('\n  Wiring context → agents (context-map):');
    try { applyContextMap({ kiroDir: c.outDir, log }); }
    catch (e) { log(`  ! context-map skipped: ${e.message}`); }
  }

  log('\n  ✓ SDLC Kit v3.0 ready. Run `bin/sdlc-doctor` to verify all installed targets.\n');
}

main().catch((e) => die(e.message));
