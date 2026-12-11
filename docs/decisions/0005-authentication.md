# 0005 — Authentication

- Status: accepted
- Date: 2026-12-11

## Decision
- **Passkeys first.** Discoverable credentials (`residentKey: required`) and
  `userVerification: required`, so login is username-less and needs a biometric/PIN.
  RP ID = `FINAPP_RP_ID` (default `financas.localhost`); changing it invalidates passkeys.
- **TOTP fallback** (email + 6-digit code) is available only after a logged-in user confirms
  it. Secrets are AES-256-GCM encrypted with `FINAPP_ENCRYPTION_KEY` (user id as associated
  data). Each time step can be used once (replay protection), ±1 step drift.
- **No open sign-up.** Users come from the seed or from invitations. The seeded first user
  receives a one-time enrollment link (an invitation bound to their existing user id).
- **Sessions** are server-side: the cookie holds a random 256-bit token, the database only its
  SHA-256. Cookie: `HttpOnly; Secure; SameSite=Strict; Path=/`. Absolute lifetime 7 days, idle
  timeout 12 h (configurable). Users can list and revoke their sessions.
- **CSRF**: SameSite=Strict plus an Origin check on every state-changing request that is not
  a bearer-token call.
- **Brute force**: per-IP and per-account rate limits counted in Postgres (`auth_attempts`,
  committed even when the request fails) and a lockout after 5 consecutive failures (15 min).
- **Pre-login data access** goes through narrow `SECURITY DEFINER` functions in schema `auth`.
  The API role never selects secret columns (public keys, token hashes, TOTP secrets).
- WebAuthn challenges are stored server-side, bound to purpose (and invitation/user) and
  deleted when consumed; the browser only holds a short-lived challenge-id cookie.
- Audit: credential, TOTP, session and invitation changes are audited with secrets redacted.
  Rate-limit counters and challenge nonces are ephemeral security bookkeeping and are not
  audited.

## Consequences
- Local development needs a trusted HTTPS origin (`make trust`) for browsers to allow WebAuthn.
- Losing all passkeys without TOTP requires an owner to issue a new enrollment link
  (`make invite`).
