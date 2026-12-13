"""
Zero-Dependency OpenTelemetry GenAI Raw Execution Trace & PII/Secret Redaction Engine.

Implements scientific harness observability from Meta-Harness (arXiv:2603.28052):
- Appends raw execution spans (invoke_agent -> execute_tool / hook_guard) in <0.2ms
  to `.sdlc/traces/<trace_id>.jsonl` with deterministic JSON key ordering.
- Scrubs secrets, credentials, tokens, connection strings, and PII at the harness boundary
  before persisting any span or incident.
- Provides per-workspace HMAC signing keys for deterministic `bin/sdlc-test-run` proofs
  so LLM agents cannot self-declare `exit_code=0` without actually executing tests.
- Includes a lightweight Runtime Drift Classifier to break infinite repetition loops
  (MAST FM-1.3, 15.7% failure mode) with controlled anti-few-shot-rut feedback.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

try:
    from .db import _find_git_context
except ImportError:
    from db import _find_git_context

KIT_VERSION = "3.0.0"

# Compiled regex patterns for harness-side PII / credential scrubbing
_SECRET_PATTERNS = [
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED_GCP_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_GL_TOKEN]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}"), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\b(?:postgres|postgresql|mysql|mariadb|mongodb|redis|amqp)s?://[^\s'\"<>]+@[^\s'\"<>]+"), "[REDACTED_DSN]"),
    (re.compile(r"(?i)\b(password|passwd|secret|api_key|apikey|access_token|refresh_token|private_key|client_secret|aws_secret_access_key)\s*([:=])\s*(['\"]?)[^\s'\",;}{]{4,}\3"), r"\1\2[REDACTED]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
]

_SENSITIVE_DICT_KEYS = {
    "password", "passwd", "secret", "api_key", "apikey", "token",
    "access_token", "refresh_token", "private_key", "client_secret",
    "authorization", "cookie", "set-cookie", "credentials", "dsn",
}

_ANTI_RUT_VARIATIONS = [
    "LOOP_DRIFT_ALERT: Identical error repeated {n} times. Stop retrying the same parameters; inspect the underlying contract or run `sdlc_inspect_query` first.",
    "PATTERN_BREAK_REQUIRED [{n}x repeat]: Mechanical retry detected. Re-read the actual source file or error constraint before your next action.",
    "CIRCUIT_BREAKER_WARNING ({n} consecutive failures): If an environment/tool defect blocks progress, report it via `sdlc_manage_lifecycle(action='report_harness_problem', ...)` instead of looping.",
]


def redact_secrets_and_pii(value: Any) -> Any:
    """Recursively scrub secrets, tokens, DSNs, and sensitive keys from strings/dicts/lists."""
    if value is None:
        return None
    if isinstance(value, str):
        out = value
        for rx, repl in _SECRET_PATTERNS:
            out = rx.sub(repl, out)
        return out
    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower().strip() in _SENSITIVE_DICT_KEYS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_secrets_and_pii(v)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [redact_secrets_and_pii(item) for item in value]
    return value


def resolve_sdlc_dir(cwd: Optional[str] = None) -> str:
    """Locate `<worktree_root>/.sdlc` (or respect `SDLC_DB_PATH` parent dir in tests)."""
    env_db = os.environ.get("SDLC_DB_PATH")
    if env_db and env_db != ":memory:":
        parent = os.path.dirname(os.path.abspath(env_db))
        if os.path.basename(parent) == "branches":
            return os.path.dirname(parent)
        return parent
    start = os.path.abspath(cwd or os.getcwd())
    wt_root, _ = _find_git_context(start)
    base = wt_root or start
    return os.path.join(base, ".sdlc")


def get_or_create_proof_key(cwd: Optional[str] = None) -> bytes:
    """Return the per-workspace secret key used to sign deterministic test execution proofs."""
    sdlc_dir = resolve_sdlc_dir(cwd)
    os.makedirs(sdlc_dir, exist_ok=True)
    key_path = os.path.join(sdlc_dir, ".proof_key")
    if os.path.isfile(key_path):
        try:
            with open(key_path, "rb") as fh:
                raw = fh.read().strip()
                if len(raw) >= 32:
                    return raw
        except OSError:
            pass
    key = secrets.token_hex(32).encode("utf-8")
    try:
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(key)
    except OSError:
        pass
    return key


def compute_proof_hmac(
    proof_id: str,
    change_id: str,
    command: str,
    exit_code: int,
    proof_kind: str = "STANDARD",
    cwd: Optional[str] = None,
) -> str:
    """Compute HMAC-SHA256 signature binding proof_id to change_id, command, exit_code, and proof_kind."""
    key = get_or_create_proof_key(cwd)
    payload = f"{proof_id}|{change_id}|{command.strip()}|{int(exit_code)}|{proof_kind}".encode("utf-8")
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def verify_proof_hmac(
    hmac_token: str,
    proof_id: str,
    change_id: str,
    command: str,
    exit_code: int,
    proof_kind: str = "STANDARD",
    cwd: Optional[str] = None,
) -> bool:
    """Constant-time verification of a test execution proof HMAC token."""
    if not hmac_token:
        return False
    expected = compute_proof_hmac(proof_id, change_id, command, exit_code, proof_kind, cwd=cwd)
    return hmac.compare_digest(expected, hmac_token)


def get_trace_file_path(change_id: Optional[str] = None, cwd: Optional[str] = None) -> str:
    """Return path to `.sdlc/traces/<change_id_or_session>.jsonl`."""
    sdlc_dir = resolve_sdlc_dir(cwd)
    traces_dir = os.path.join(sdlc_dir, "traces")
    os.makedirs(traces_dir, exist_ok=True)
    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", (change_id or "session").strip()) or "session"
    return os.path.join(traces_dir, f"{safe_id}.jsonl")


def detect_repeated_error_drift(
    trace_path: str,
    actor_role: str,
    error_type: Optional[str],
    threshold: int = 2,
) -> Optional[str]:
    """
    Inspect the tail of `trace_path`. If the last `threshold` spans for `actor_role`
    already failed with the identical `error_type` (so this current error makes `threshold + 1`),
    return a varied anti-few-shot-rut warning message.
    """
    if not error_type or not os.path.isfile(trace_path):
        return None
    try:
        with open(trace_path, "r", encoding="utf-8") as fh:
            lines = fh.readlines()[-15:]
        consecutive = 0
        for raw in reversed(lines):
            rec = json.loads(raw)
            if rec.get("actor_role") != actor_role:
                continue
            attrs = rec.get("attrs") or {}
            if rec.get("status") == "ERROR" and attrs.get("error.type") == error_type:
                consecutive += 1
            else:
                break
        total = consecutive + 1
        if total > threshold:
            tmpl = _ANTI_RUT_VARIATIONS[(total - threshold - 1) % len(_ANTI_RUT_VARIATIONS)]
            return tmpl.format(n=total)
    except Exception:
        return None
    return None


def emit_otel_span(
    span_kind: str,
    name: str,
    actor_role: str = "unknown",
    change_id: Optional[str] = None,
    phase: Optional[str] = None,
    model_tier: str = "frontier-lean",
    active_skills: Optional[List[str]] = None,
    attrs: Optional[Dict[str, Any]] = None,
    status: str = "OK",
    error_type: Optional[str] = None,
    duration_ms: float = 0.0,
    cwd: Optional[str] = None,
) -> Optional[str]:
    """
    Append one OpenTelemetry GenAI raw execution span to `.sdlc/traces/<change_id>.jsonl`.
    Fail-silent: never raises into business logic. Returns drift hint string if loop detected.
    """
    try:
        trace_path = get_trace_file_path(change_id, cwd=cwd)
        drift_hint = None
        if status == "ERROR" and error_type:
            drift_hint = detect_repeated_error_drift(trace_path, actor_role, error_type)

        merged_attrs = redact_secrets_and_pii(dict(attrs or {}))
        merged_attrs["duration_ms"] = round(float(duration_ms), 3)
        if error_type:
            merged_attrs["error.type"] = str(error_type)
        if drift_hint:
            merged_attrs["drift.alert"] = drift_hint

        span = {
            "active_skills": list(active_skills or []),
            "actor_role": str(actor_role or "unknown"),
            "attrs": merged_attrs,
            "kit_version": KIT_VERSION,
            "model_tier": model_tier,
            "name": str(name),
            "phase": phase,
            "span_kind": span_kind,
            "status": status,
            "trace_id": change_id or "session",
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with open(trace_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(span, sort_keys=True, ensure_ascii=False) + "\n")
        return drift_hint
    except Exception:
        return None


def read_trace_spans(change_id: str, cwd: Optional[str] = None, limit: int = 500) -> List[Dict[str, Any]]:
    """Read up to `limit` most recent raw OTel spans for `change_id`."""
    trace_path = get_trace_file_path(change_id, cwd=cwd)
    if not os.path.isfile(trace_path):
        return []
    spans: List[Dict[str, Any]] = []
    try:
        with open(trace_path, "r", encoding="utf-8") as fh:
            for line in fh.readlines()[-limit:]:
                line = line.strip()
                if line:
                    spans.append(json.loads(line))
    except Exception:
        pass
    return spans
