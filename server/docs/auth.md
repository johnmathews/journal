# Authentication & Multi-User Architecture

**Status:** active reference doc. **Last reviewed:** 2026-12-02 against `src/journal/services/auth.py`,
`src/journal/auth.py`, `src/journal/demo_policy.py`, `src/journal/ratelimit.py`,
`src/journal/services/password_policy.py`, `src/journal/services/runtime_settings.py` and `src/journal/auth_api/`
(tests: `test_demo_lock.py`, `test_demo_free.py`, `test_auth_lockout.py`, `test_auth_ratelimit.py`,
`test_password_policy.py`). See [`security.md`](security.md) for the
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
example "Choose a less common password." Login never refuses a password over the policy, so existing passwords keep
working; a successful login whose password fails it logs a WARNING naming the user and the rule, never the password.

Registration is controlled by the `registration_enabled` runtime setting, which is persisted in
the `runtime_settings` table and editable via `PATCH /api/settings/runtime` (admin only). The
initial seed value is taken from the `REGISTRATION_ENABLED` environment variable (default:
`false`); after the first start, the runtime-settings row wins, so changing the variable later does nothing. The
frontend checks `GET /api/auth/config` to show/hide the registration link, and the `POST /api/auth/register`
handler reads the runtime value on every request (`auth_api/account.py`) and answers 403 `registration_disabled`
when it is off.

In production registration has been closed since 2026-12-02: the Admin toggle is off and the env var is `false`
(verified live: `GET /api/auth/config` returns `false`, a register POST gets 403). To add an account, switch it on
briefly in Admin → Runtime (there is no CLI that creates users), then off again.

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
5. The client's `initialize` request opens an MCP session, and the response's `mcp-session-id` header names it.
   `McpSessionOwnerMiddleware` (`auth.py`) records the user who opened it. A later request carrying that session
   ID passes only if it is authenticated as the same user. Any other request gets the SDK's own 404
   `Session not found`, as for a session that does not exist, so a tool call always runs as the user who sent it.
   The table is per process and bounded (10,000 sessions, oldest dropped first). The SDK (2.x) also closes a
   session after 30 minutes without a request. A dropped, expired or restarted session answers 404, and MCP
   clients then open a new one.

## Account Lockout and Login Errors

Failed logins are counted for two kinds of client (`AuthService.authenticate`):

- **A known browser.** After a successful login the server sets a `login_device` cookie: a signed token for that
  account, valid for a year, sent only to `POST /api/auth/login` (`HttpOnly`, `Secure`, `SameSite=Strict`). A browser
  that presents it has its own counter: 5 failures lock that browser out for 15 minutes, nobody else.
- **Every other client** shares the account's counter: 5 failures lock all unknown clients out for 15 minutes. That
  bounds guessing however many addresses an attacker uses, and it never locks out a known browser.

A counter resets on a successful login. Constants live in `src/journal/services/auth.py` (`_MAX_FAILED_ATTEMPTS`,
`_LOCKOUT_MINUTES`, `LOGIN_DEVICE_MAX_AGE_S`). A new browser, or one with cleared cookies, is an unknown client
until its first successful login, so sign in once on each device while the account is not under attack.

Demo accounts are never locked and get no cookie: many visitors share the login, so a lockout would let one of them
shut out the rest.

Every failed login answers 401 with "Invalid email or password": unknown email, wrong password,
locked account and disabled account alike. Every failure also spends one Argon2 verify, against a
throwaway hash when there is no real one to check, so response time does not give the answer away
either. Login never reveals which emails exist; the real reason goes to the server log.

## Rate Limiting

`AuthRateLimitMiddleware` (`src/journal/ratelimit.py`) allows 10 POSTs per 5 minutes per client
per path on login, register, forgot-password and reset-password, then answers 429. It is on by
default (`AUTH_RATE_LIMIT_*`). In front of it, the webapp's nginx limits credential POSTs, search and
the whole API per visitor ([`webapp/docs/deployment.md`](../../webapp/docs/deployment.md)).

The client is the TCP peer, unless the peer is in `TRUSTED_PROXY_CIDRS` (default `172.16.0.0/12`,
Docker's range; production narrows it to the small network the webapp's nginx shares with the server): then it is the `X-Real-IP` header nginx sets. nginx
takes the visitor's address from Cloudflare's `CF-Connecting-IP`, trusted only from the cloudflared
host (`webapp/nginx.conf`). So each visitor behind the tunnel gets their own budget, and a LAN client
calling `:8400` directly cannot choose its bucket by setting `X-Real-IP`. An IPv6 client is keyed on
its /64, so rotating addresses within one allocation does not reset the budget; an IPv4-mapped IPv6
address counts as its IPv4 address.

## Demo Accounts

A demo account (`users.is_demo = 1`) is one login shared by many visitors, and it is **read-only**: visitors may
read the whole journal and search it, but may not change anything or make the server pay a model provider.
`RequireAuthMiddleware` answers 403 `{"error": "demo_locked", "message": "Locked in the demo account."}` to
(`src/journal/demo_policy.py`):

- every POST, PUT, PATCH and DELETE except the two in `DEMO_ALLOWED_WRITES`: `POST /api/auth/logout`, and
  `PATCH /api/users/me/preferences`, which accepts only the appearance keys (`accent` and the layout keys) and rejects
  the whole body otherwise;
- the reads in `DEMO_DENY_RULES`: the Garmin and Strava routes, every `/api/admin` route, and `/mcp`.

Writes are denied by default, so a new write route is closed to demo accounts until someone adds it to
`DEMO_ALLOWED_WRITES`. `GET` on preferences never returns Pushover keys. The demo check runs before the nightly
refresh gate, so a write during the maintenance window gets 403, not 503. `tests/test_demo_lock.py` covers the rules;
`tests/test_demo_free.py` calls every route as a demo account with spies on each paid provider and fails on any that
reaches one, except `GET /api/search`, which keeps full hybrid search (a query embedding and a rerank).

Set the flag with `PATCH /api/admin/users/{id}` (`{"is_demo": true}`) or
`uv run journal users set-demo --user-id N [--off]`. Both refuse an admin account. Because a demo account cannot set
`author_pronouns` itself, the operator sets it with `uv run journal users set-pronouns --user-id N {she,he,they}`.

### One-click sign-in ("Try the demo")

`POST /api/auth/demo {"corpus": "pepys"}` opens a demo account by its diary, with no password, and
`GET /api/auth/config` lists the diaries it offers (`demo_accounts`). A demo account qualifies when it is active,
verified, `is_demo` and has a known `demo_corpus`; when two share a diary the lowest id wins
(`src/journal/services/demo/sign_in.py`). The route is in `PUBLIC_PATHS` and `RATE_LIMITED_AUTH_PATHS`, and nginx's
`auth` zone limits it with the other auth POSTs. It reads only an `application/json` body (415 otherwise), so a
cross-site HTML form cannot sign a visitor in to a demo account (login CSRF), and the Lax session cookie means a
cross-site POST carries no session to revoke. It sets no `login_device` cookie and revokes a session cookie already
on the request. The `demo_sign_in_enabled` runtime setting (Admin → Runtime, seeded from `DEMO_SIGN_IN_ENABLED`,
default on) turns both off. The password still exists for operators; nothing about it reaches the browser.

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
An MCP session belongs to the user who opened it (see [Login Flow (MCP / API)](#login-flow-mcp--api)).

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
| `DEMO_SIGN_IN_ENABLED` | `true` | Initial seed for the `demo_sign_in_enabled` runtime setting ("Try the demo" on the sign-in page). After first start, the runtime-settings row is authoritative. |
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
