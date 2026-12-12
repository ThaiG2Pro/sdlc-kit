---
title: Security & Logging Rules
version: 2.0.0
scope: all-projects
enforcement: CRITICAL
inclusion: fileMatch
fileMatchPattern: '**/*.{ts,tsx,js,jsx,mjs,cjs,vue,php,py,go,rb,java,kt}'
---

# Security Invariants (Non-Negotiable)

1. **No Hardcoded Secrets**: Never commit API keys, tokens, passwords, or private keys. Use env vars / secret managers.
2. **Boundary Input Validation**: Validate and sanitize all external input (HTTP params, body, headers, webhooks, file uploads) with strict schemas.
3. **Parameterized Queries Only**: Never interpolate untrusted input into SQL/NoSQL/shell commands.
4. **Auth & Authorization (RBAC/IDOR)**: Enforce authentication and resource-ownership checks on every protected endpoint — never trust client-supplied user/tenant IDs.
5. **No PII/Secrets in Logs**: Never log passwords, tokens, session cookies, credit cards, or raw PII. Redact before logging.
6. **Safe Error Responses**: Return generic error messages externally; never leak stack traces, SQL errors, or internal paths to clients.
