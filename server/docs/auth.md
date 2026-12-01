# Authentication & Multi-User Architecture

**Status:** active reference doc. **Last reviewed:** 2026-12-01 against `src/journal/services/auth.py`,
`src/journal/auth.py`, `src/journal/demo_policy.py`, `src/journal/ratelimit.py`,
`src/journal/services/password_policy.py` and `src/journal/auth_api/` (tests: `test_demo_lock.py`,
`test_auth_ratelimit.py`, `test_password_policy.py`). See [`security.md`](security.md) for the
broader security posture and [`security-roadmap.md`](security-roadmap.md) for outstanding work.

The journal server supports multiple users with per-user data isolation. Two authentication
mechanisms are supported:

1. **Cookie sessions** — used by the web frontend (httpOnly, Secure, SameSite=Lax, 7-day max-age)
2. **API keys (bearer tokens)** — used by MCP clients and external API consumers

## User Model

Each user has:

- `email` — unique identifier (case-insensitive), used for login
- `display_name` — human-friendly name shown in the UI
- `password_hash` — Argon2id hash (NULL for social auth users, future)
- `is_admin` — admin flag (can manage other users)
- `is_active` — account enabled/disabled by admin
- `email_verified` — must be true before the user can access the app
- `is_demo` — a shared demo login; see [Demo accounts](#demo-accounts). Never set together with `is_admin`: two
  triggers on `users` (migration 0039) refuse the combination.

## Registration Flow

1. User submits email, password, display_name to `POST /api/auth/register`
2. Server creates user with `email_verified=false`
3. Server sends verification email with a signed token (24h expiry)
4. User clicks link → `GET /api/auth/verify-email?token=...`
5. Server sets `email_verified=true`, user can now access the app

A new password (register and reset) must be 8 to 1024 characters, must not be one of the ~2,000 common passwords of
that length in `src/journal/resources/common-passwords.txt` (case-insensitive), and must not contain the email's local
part or a part of the display name of four letters or more. The 400 `weak_password` body says which rule failed, for
example "Choose a less common password." Login never applies the policy, so existing passwords keep working.

Registration is controlled by the `registration_enabled` runtime setting, which is persisted in
the `runtime_settings` table and editable via `PATCH /api/settings/runtime` (admin only). The
initial seed value is taken from the `REGISTRATION_ENABLED` environment variable (default:
`false`); after the first start, the runtime-settings row wins. The frontend checks
`GET /api/auth/config` to show/hide the registration link, and the `POST /api/auth/register`
handler reads the runtime value on every request (`auth_api/account.py`). In prod (2026-05-09)
this is set to `true`.

## Login Flow (Web)

1. User submits email + password to `POST /api/auth/login`
2. Server verifies via Argon2id, generates a random session token (`secrets.token_urlsafe(32)`)
3. Only the SHA-256 hash of the token is stored in `user_sessions.id` — the raw token is never persisted
4. Response includes `Set-Cookie: session_id=<raw_token>; HttpOnly; Secure; SameSite=Lax`
5. On each request, the middleware hashes the cookie value and looks up the hash in the DB
6. Sessions expire after 7 days (configurable via `SESSION_EXPIRY_DAYS`), to the second

## Login Flow (MCP / API)

1. User generates an API key via the web UI (`POST /api/auth/api-keys`), optionally with an expiry (`expires_days` or
   `expires_at`, see [api.md](api.md#post-apiauthapi-keys))
2. Key is shown once (format: `jnl_<random>`)
3. User adds the key to their MCP client config:
   ```json
   {
     "mcpServers": {
       "journal": {
         "url": "https://journal.itsa-pizza.com/mcp",
         "headers": {
           "Authorization": "Bearer jnl_..."
         }
       }
     }
   }
   ```
4. Server validates the key by SHA-256 hashing and looking up in `api_keys`

## Account Lockout and Login Errors

After 5 consecutive failed login attempts, the account is locked for 15 minutes. The counter
resets on successful login. Constants live in `src/journal/services/auth.py`
(`_MAX_FAILED_ATTEMPTS`, `_LOCKOUT_MINUTES`). Demo accounts are never locked: many visitors share
the login, so a lockout would let one of them shut out the rest.

Every failed login answers 401 with "Invalid email or password": unknown email, wrong password,
locked account and disabled account alike. Every failure also spends one Argon2 verify, against a
throwaway hash when there is no real one to check, so response time does not give the answer away
either. Login never reveals which emails exist; the real reason goes to the server log.

## Rate Limiting

`AuthRateLimitMiddleware` (`src/journal/ratelimit.py`) allows 10 POSTs per 5 minutes per client
per path on login, register, forgot-password and reset-password, then answers 429. It is on by
default (`AUTH_RATE_LIMIT_*`).

The client is the TCP peer, unless the peer is in `TRUSTED_PROXY_CIDRS` (default `172.16.0.0/12`,
Docker's range, where the webapp's nginx lives): then it is the `X-Real-IP` header nginx sets. nginx
takes the visitor's address from Cloudflare's `CF-Connecting-IP`, trusted only from the cloudflared
host (`webapp/nginx.conf`). So each visitor behind the tunnel gets their own budget, and a LAN client
calling `:8400` directly cannot choose its bucket by setting `X-Real-IP`. An IPv6 client is keyed on
its /64, so rotating addresses within one allocation does not reset the budget; an IPv4-mapped IPv6
address counts as its IPv4 address.

## Demo Accounts

A demo account (`users.is_demo = 1`) is one login shared by many visitors. Visitors may use the journal
itself: read, search, chat, edit, upload, entities and storylines. They may not change the account.
`RequireAuthMiddleware` answers 403 `{"error": "demo_locked", "message": "Locked in the demo account."}`
on the routes `src/journal/demo_policy.py` denies:

- API key create and revoke, `PATCH /api/auth/me`, resend-verification
- notification validate and test
- every Garmin and Strava route, fitness sync and backfill
- every `/api/admin` route, settings writes, and `/mcp`
- context-file writes (`PUT` and `DELETE` under `/api/users/me/context-files`); `GET` is allowed

`PATCH /api/users/me/preferences` accepts only the appearance keys (`accent` and the layout keys) and
rejects the whole body otherwise (so a demo account cannot set `author_pronouns`); `GET` never returns Pushover keys. `tests/test_demo_lock.py` fails
when a new POST, PUT, PATCH or DELETE route has no demo decision: add it to a deny rule or to
`DEMO_ALLOWED_MUTATIONS`.

Set the flag with `PATCH /api/admin/users/{id}` (`{"is_demo": true}`) or
`uv run journal users set-demo --user-id N [--off]`. Both refuse an admin account. Because a demo account cannot set
`author_pronouns` itself, the operator sets it with `uv run journal users set-pronouns --user-id N {she,he,they}`.

During its nightly maintenance window a demo account answers 503
`{"error": "demo_refreshing", "message": "This demo is refreshing. Try again in a few minutes."}` with
`Retry-After: 60` on every route the demo lock does not already refuse with 403, except `GET /api/auth/me` and
`POST /api/auth/logout` (the middleware's
`refresh_gate`, `src/journal/services/demo/gate.py`). Other accounts are unaffected. The window and the reset:
[`../../docs/demo-accounts.md`](../../docs/demo-accounts.md).

## Password Reset

1. User submits email to `POST /api/auth/forgot-password` (always returns 200, regardless of
   whether the email exists — prevents enumeration)
2. If the email exists, server sends a reset email with a signed `itsdangerous` token
   (30 min expiry, salt `password-reset`)
3. User clicks link → `/reset-password?token=...` (frontend can pre-validate via
   `GET /api/auth/verify-reset-token?token=...`)
4. User submits new password to `POST /api/auth/reset-password`
5. On success, all of the user's existing sessions are deleted (`AuthService.reset_password`
   calls `delete_user_sessions`) and the lockout counter is cleared.

Reset tokens are single-use: each carries a fingerprint of the password hash it was issued
against (`AuthService.generate_reset_token`), so any successful reset invalidates every
outstanding token. The reset route checks the token before the password policy, because the
token names the account whose email and name the policy needs.

## Data Isolation

All user-generated data is scoped by `user_id`:

- **entries** — `user_id` column, all queries filtered
- **entities** — `user_id` column, UNIQUE constraint includes user_id
- **jobs** — `user_id` column, admins can see all
- **ChromaDB vectors** — `user_id` in metadata, filtered via `where` clause
- **FTS5 search** — scoped via JOIN with entries table

A user can never see another user's data through any API endpoint or MCP tool.

Every write names its owner. The ingest methods (`IngestionService.ingest_*`, re-embed and rechunk),
`SQLiteEntityStore.create_entity` and entity extraction take a required `user_id`; there is no fallback to
user 1. A background ingest or re-embed job with no user fails with "Couldn't ingest the images: no user was
given, …" in the job history instead of writing into the owner's journal (`services/ingestion/ownership.py`).
The CLI ingest commands take a required `--user-id`.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `JOURNAL_SECRET_KEY` | (required) | Secret for signing reset / verification tokens (`itsdangerous`). Server fails closed at startup if unset. |
| `REGISTRATION_ENABLED` | `false` | Initial seed for the `registration_enabled` runtime setting. After first start, the runtime-settings row is authoritative. |
| `SESSION_EXPIRY_DAYS` | `7` | Session lifetime in days |
| `AUTH_RATE_LIMIT_ENABLED` | `true` | Per-client rate limit on the anonymous auth POSTs |
| `AUTH_RATE_LIMIT_MAX_REQUESTS` | `10` | Requests allowed per window, per client and path |
| `AUTH_RATE_LIMIT_WINDOW_SECONDS` | `300` | Window length |
| `TRUSTED_PROXY_CIDRS` | `172.16.0.0/12` | Peers whose `X-Real-IP` the rate limiter believes (comma or space separated; empty trusts none). Never include the LAN. |
| `SMTP_HOST` | `smtp.gmail.com` | SMTP server for sending emails |
| `SMTP_PORT` | `465` | SMTP port (SSL) |
| `SMTP_USERNAME` | (empty) | SMTP username |
| `SMTP_PASSWORD` | (empty) | SMTP password (Gmail App Password) |
| `SMTP_FROM_EMAIL` | (empty) | From address for system emails |
| `APP_BASE_URL` | `http://localhost:5173` | Base URL for email links |

## Admin Panel

Admin users (`is_admin=true`) can:

- View all users with stats (entry count, word count, job count)
- Enable/disable user accounts
- Promote/demote admin status
- Mark a user as a demo account (`is_demo`)
- Trigger live config reloads via the two `POST /api/admin/reload/{mood-dimensions, entity-casing}` endpoints — see `configuration.md`.
- Edit the `pricing` table and runtime feature flags (`PATCH /api/settings/pricing`, `PATCH /api/settings/runtime`).

Access the admin panel via `/admin` in the web UI (link visible only to admins). Routes are implemented in
`src/journal/auth_api/admin.py` (after the 2026-05-08 `auth_api/` package split).
