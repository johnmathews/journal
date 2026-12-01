# Demo accounts, stage D: the settings and demo mode in the webapp

> Purpose: the fourth of six PRs towards two shared demo accounts (Samuel Pepys, Dorothy
> Wordsworth). This one gives every account a screen for its context files and pronouns, and
> shows a shared demo login what it can't change.

## 1. Brief

Stage C (#69) moved context files and the narrator's pronouns to each account, server side.
Stage D builds their UI (W13) and the webapp's demo mode (W14) from the owner's picks on the W12
mockups, folded in from `d107088`. Tracking issue #65; run `manual-20261130T223505Z`.

## 2. What changed

- **Settings → Context files** (new tab after Profile). One row per file, opening in place, with
  a usage meter. The 32 KB and 100 KB caps are checked in the browser before saving. Add has
  starters (people, places, glossary) on an empty account; Delete asks first.
- **Profile → Pronouns:** she / he / they, saved on pick, with a sample chapter line. The display
  name's help text now says it names the author in storyline chapters.
- **Demo mode** (`user.is_demo`):
  - a strip above the shell on every page;
  - the Notifications and Fitness tabs and the API Keys link carry a padlock;
  - their pages open with a lock line, and their controls sit disabled at 50%;
  - on Profile the name's Edit and the pronouns are disabled;
  - context files are read-only.
- **Refreshing page.** A 503 `demo_refreshing` replaces the whole app with "This demo is
  refreshing". Try again, plus a check by itself every minute, probe
  `GET /api/users/me/preferences` and reload the page once it answers.
- **Sign-out and session expiry reload the app** (`hardNavigate`). A full page load empties every
  store, so the next account on the tab sees nothing of the last (F18).
- **Design system:** two new cards, Banner and Locked (README and preview each, required by the
  gate). The mockup README and the system's decisions table record the picks.
- **Docs:** webapp `auth.md` (a "Demo accounts" section), `architecture.md`, `element-naming.md`
  §1.5, `brand.md`.

## 3. Found on the way

- **Confirmed in the browser, then by a red test:** the first version of the 401 handler reloaded
  the page whenever a data call answered 401. On a cold load of `/login`, the shell mounts briefly
  before the router settles and calls `/api/jobs` and `/api/fitness/sync/status` with no session.
  Each 401 reloaded the page, which repeated the calls: an endless reload loop (Playwright saw
  hundreds of `/api/jobs` 401s in 1.5 s). Fix: `expireSession()` reloads only when a user was
  signed in; otherwise the router goes to `/login?expired=1`, as before.
- **From the code review (confirmed by red tests, then fixed):**
  - a pronoun pick could end on the wrong value when an older save failed after a newer one
    succeeded, and a slow first load could undo a pick (latest pick now wins);
  - text typed while a context file was saving was thrown away;
  - a failed starter button showed no error (the message went to the closed dialog);
  - a failed load had no retry;
  - the minute timer and Try again could run two probes and reload twice.
- **Not changed from the review:** a reload cycle if W16 opened routes one at a time (the W16
  contract closes all of a demo account's data routes together), and the delete button's
  `bg-red-500` (the design system's Danger recipe, which has no token yet).
- The login rate limiter (Stage B, W5) answered 429 after about five scripted sign-ins in a few
  minutes. That is the limiter working. Local screenshot runs need `AUTH_RATE_LIMIT_ENABLED=false`.

## 4. Decisions

- **Reload, not store resets.** Most stores are setup stores without `$reset`, and some API
  modules hold module-level caches. A page load clears all of it and cannot miss a store added
  later. The cost is one reload at sign-out.
- **No Rename** on a context file, though the mockup drew one: the server has no rename route, and
  save-new-then-delete-old is not atomic.
- **Add creates the file empty** (`PUT` with `""`) and opens it, so the name is checked by the
  server at once.
- **A locked panel is a `<fieldset disabled>`** at 50%, which disables every control in it,
  including ones added later. The lock line sits outside it at full colour.
- **Contract for W16** (written into webapp `auth.md`): the window's 503 body is
  `{"error": "demo_refreshing", "message": "This demo is refreshing. Try again in a few
  minutes."}`, `GET /api/users/me/preferences` must get the 503, and `GET /api/auth/me` and
  logout must not.

## 5. What is deliberately not done

- **The server's 503 itself** is W16 (Stage E). Until then the refreshing page shows only when a
  test injects the 503.

## 6. Verification

- Each unit was red first, against stub modules so the red was behavioural:
  - context-files API, 3 failing on `not implemented`;
  - store and helpers, 8;
  - auth `isDemo`, sign-out reload and expiry, 5;
  - `ContextFilesSettings`, 12;
  - `PronounsField`, 5;
  - SettingsView tabs and locks, 7;
  - sidebar and API Keys locks, 2;
  - banner, client 503, refresh store, refreshing page, App and layout, 10;
  - the reload loop, 2;
  - the review fixes, 6, and the demo API Keys empty state, 1.
- Webapp: 2199 passed, branches 86.29% (`npm run test:coverage`). Lint, format, contract, icon,
  token checks and the build pass. Design-system gate `--complete` passes.
- **Seen running locally** (Playwright at 1280 and 390 px, light and dark):
  - a local demo account showed the strip, the locks and the read-only files;
  - an injected 503 showed the refreshing page;
  - for an ordinary account, adding, saving, reloading and deleting a file and picking pronouns
    round-tripped through the real server;
  - no page overflowed sideways.
- Nothing here was observed in production.
