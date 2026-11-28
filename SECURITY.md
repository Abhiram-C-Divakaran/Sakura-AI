# Security Policy

## Project Status

Sakura AI is currently an **automated-CI and UAT-verified Release Candidate** (not a live public SaaS service). Security controls are verified continuously across local regression suites and four required GitHub Actions CI pipelines.

---

## Reporting a Vulnerability

Please **do not open public GitHub issues** for suspected security vulnerabilities (such as authentication bypasses, cross-tenant IDOR, sandbox escapes, or secret exposure).

Instead, please report vulnerabilities privately through **GitHub Private Vulnerability Reporting** on this repository (`Security` tab -> `Report a vulnerability`), including:
1. Affected component and file path (e.g., `anime-ai/backend/coding/sandbox_service.py`).
2. Minimal reproduction steps or proof-of-concept request.
3. Expected vs. observed security boundary behavior.

---

## Implemented Security Controls

See [`docs/testing/SECURITY_VERIFICATION.md`](docs/testing/SECURITY_VERIFICATION.md) and [`docs/portfolio/TECHNICAL_DEEP_DIVE.md`](docs/portfolio/TECHNICAL_DEEP_DIVE.md#12-defense-in-depth-security-boundaries) for verified evidence covering:
- **`PyJWT` (`HS256`) & Passlib (`pbkdf2_sha256`):** Actively maintained JWT verification, password complexity checks, Fernet-encrypted integration secrets (`auth/crypto.py`), and fail-closed production secret guards (`config/settings.py`).
- **Zero Credentials in URLs:** Header-only `Authorization: Bearer` file downloads (`?token=` rejected `HTTP 401`) and 60-second single-use `websocket_tickets`.
- **Multi-Tenant Isolation:** Strict `user_id` scoping (`404` on cross-tenant access; `400` on malformed UUIDs), `users/<user_id>/...` storage prefixes, and `ALLOWED_USER_TASK_TYPES` task allowlisting.
- **Abuse & Proxy Hardening:** Redis sliding-window rate limits with CIDR-validated `X-Forwarded-For` (`TRUSTED_PROXY_CIDRS`, fail-closed `503` in prod), atomic UTC-day `user_usage_quotas`, and `images.unoptimized: true` disabling `/_next/image`.
- **Docker Sandbox Isolation:** Dedicated `sandbox-executor` service (`:9000`) isolating `/var/run/docker.sock`, running ephemeral non-root (`1001:1001`) containers with `--network none`, `--cap-drop ALL`, `no-new-privileges:true`, CPU/RAM/PID limits, single-workspace mounts, and single-use Redis-consumed HMAC capabilities.
