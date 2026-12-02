# Demo accounts: getting the journal ready to open to the public

Tracking issue #65, units W21 to W26. The owner decided on 2026-12-02 to open the whole journal host to the public
for the two demo accounts, after reading a security review (W20, kept out of the repo). These units are the changes
that review asked for before anything is opened. Opening the host itself (W27) is the owner's change in Cloudflare
and comes after this.

## 1. What was done

- **Read-only demo accounts (W21, #75).** Every write a demo account makes gets 403 `demo_locked`, except logging out
  and the appearance preferences. Writes are denied by default, so a new route is closed to demo accounts until
  someone allows it in `demo_policy.py`. The demo check runs before the nightly refresh gate. `test_demo_free.py`
  calls every route as a demo account with spies on each paid provider: before the change eight POST routes reached
  one, after it none, except `GET /api/search`, which the owner kept as full hybrid search. The webapp locks every
  refused control with the design system's Locked pattern; no new visual was needed.
- **The owner's login (W23, #74).** A browser that has signed in carries a signed `login_device` cookie and keeps its
  own count of failed logins. Unknown clients share the account's count, so guessing stays bounded, and failures
  from strangers can no longer lock the owner's usual browsers out. Demo accounts still never lock.
- **nginx limits and headers (W24, #76).** Three `limit_req` zones keyed on the visitor's address: credential POSTs
  under `/api/auth/`, `GET /api/search` (the one paid call left to a demo account), and the whole API with a wide
  burst. Security headers on every response. Checked against a local nginx 1.31.6 before merging. The gate's first
  round added the search zone: without it, search fell only under the API's 20 a second.
- **Registration and the trusted proxy (W22 + W25, home-server PR #521).** `journal-webapp` moves to a small
  network of its own, shared only with `journal-server`, and the server trusts `X-Real-IP` from that subnet alone
  instead of every Docker network on the VM. `REGISTRATION_ENABLED=false` in the infra template.
- **Docs (W26).** `server/docs/auth.md`, `security.md` and `security-roadmap.md`, `configuration.md`,
  `docs/demo-accounts.md`, the webapp's `auth.md`, `architecture.md` and `element-naming.md`, and the compose
  mirror now describe the read-only demo, the per-browser lockout, the nginx layer and the narrowed proxy range.

## 2. Lessons

- **The registration env var was not the switch.** `registration_enabled` is a runtime setting. The env var only
  seeds the database row when it is missing, and production's row has said `true` since April, so the infra change
  alone would have closed nothing. The real switch is Admin → Runtime → User Registration, which the owner turns
  off. The template still sets `false` so a rebuilt database starts closed. There is no CLI that creates users, so
  adding a demo account now means switching registration on for a minute.
- **A static IP was the wrong thing to trust.** What's Up Docker recreates the webapp on every release, so trusting
  the whole small subnet holds up whatever address the container gets.
- **nginx drops inherited headers** in any location that sets its own `add_header`. Three locations set
  `Cache-Control`, so they repeat the security headers; a local check against every location type caught nothing
  missing.

## 3. Verified

- W21 and W23 live on 2026-12-02: `journal-server` on `10de263` at 14:18 CET with a clean startup log;
  `journal-webapp` recreated at 14:13 CET.
- W24 live at 15:54 CET: on `media`, `nginx -T` in `journal-webapp` shows the three zones, `limit_req_status 429` and
  `server_tokens off`, and `curl -D -` on `:8402` returns the four headers, on a page and on `/api/`, with `Server: nginx`.
- W22 + W25: `make check --diff` showed exactly the compose, `.env` and restart changes, and `make ci-offline`
  passed. The owner switched the Admin toggle off, then `make media LIMIT=media-vm TAGS=journal` ran from 16:45 to
  16:46 CET (failed=0, the same three changes). Afterwards all 21 containers on `media` were up again;
  `/api/auth/config` returned `false` and a register POST got 403 `registration_disabled`; `journal-server` has
  `TRUSTED_PROXY_CIDRS=172.30.84.0/29` and sits on `media_default` and `media_journal-proxy`, while `journal-webapp`
  is on `media_journal-proxy` alone; the server log showed no errors.
- After the owner signed in through the public URL, nginx's log held public client addresses again (counted, not
  printed), so the visitor's address still reaches nginx. Server side: the server trusts the webapp's peer by config
  and tests; its limiter keys are not logged, so that half was not observed.
- W24's login burst, 16:55 CET, on the owner's go: 8 login POSTs for a non-existent `.invalid` email from the VM to
  `localhost:8402` got `401` six times from the app, then `429` twice as nginx's own HTML page.
- home-server#521 merged as `6876730` at 16:55 CET, so the infra `main` matches what was applied.
- This PR's predecessor, #77, merged as `231ff2f` at 17:37 CET. `journal-server` redeployed on it at 17:45 CET, and
  What's Up Docker's recreate kept both networks, `TRUSTED_PROXY_CIDRS` and registration off.

- W27, later the same day, made in Cloudflare by the owner and the coordinator: a rate-limiting rule on `POST /api/*` and
  `GET /api/search` for the host, HSTS on that host only, and an Access application of its own for the journal host that lets everyone through,
  leaving the wildcard application untouched. Checked from this Mac at 20:58–21:05 CET with no Access cookie
  (`strongly supported`, since a bypass rule for this machine's address cannot be ruled out from here): `/` and
  `/api/auth/config` answer 200 from the app, `/api/auth/me` gets the app's 401, and `Strict-Transport-Security:
  max-age=15552000` is on the response. The coordinator's outside checks are on #65.

## 4. What is deliberately not done

- The owner signed in again on two browsers before the host opened; other devices (the phone) pick up the new login
  cookie at their next sign-in.
- The webapp image still has no revision label (#28), so a webapp deploy is confirmed by its start time and config,
  not its commit.
- The rest of the Content Security Policy (`security-roadmap.md` #9), a `Permissions-Policy`, and per-user spend
  quotas.
