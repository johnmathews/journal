# Try the demo: one-click sign-in to the demo accounts

The owner asked on 2026-12-04 for a "Try the demo" button on the sign-in page that opens the Pepys or Dorothy demo
account. One branch (`demo-login-button`), server and webapp together.

## 1. Decisions

- **No password in the browser.** A webapp-only button would have shipped the demo passwords in the public bundle
  and repo. Instead `POST /api/auth/demo {"corpus": "pepys"}` opens the account by its diary, and
  `GET /api/auth/config` lists the diaries on offer (`demo_accounts`). The webapp knows the diaries by name only,
  never by id or email.
- **Layout B, over the recommended A.** Mockup `brand/design-system/mockups/261204-try-the-demo` drew three options
  on the real sign-in card. The owner picked one secondary "Try the demo" button that shows the diarists in place,
  which keeps the card as quiet as before until someone asks. The diarist button became a new design-system card,
  ChoiceButton.
- **Same protections as login.** The route is public and in the per-IP auth rate limiter, and nginx's `auth` zone
  already covers every POST under `/api/auth/`. It sets no `login_device` cookie, since a demo account is never
  locked, and revokes a session cookie already on the request, so switching diaries leaves no live session behind.
- **A switch, on by default.** `demo_sign_in_enabled` (Admin → Runtime, seeded from `DEMO_SIGN_IN_ENABLED`) hides the
  button and closes the route. A server with no demo accounts lists none, so dev and other installs see nothing new.
- **Sentence case.** "Sign In" became "Sign in" on this screen, as `voice.md` asks when a screen is touched.

## 2. Gotchas

- A runtime setting's description may not contain "password": `test_settings_does_not_leak_secrets` scans the
  settings payload for it.
- The session cookie is `Secure`, so Starlette's plain-http TestClient never sends it back. The tests pass
  `cookies={"session_id": …}` explicitly, as the other auth tests do.

## 3. What to watch

Opening an account with one click will bring more visitors than a shared password did. Search is still the only
paid call a demo visitor can make, and nginx limits it per visitor. Watch the embedding and rerank spend over the
first weeks.
