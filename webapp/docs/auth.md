# Frontend Authentication

The webapp uses cookie-based sessions for authentication. The backend sets an httpOnly session
cookie on login; the browser sends it automatically on every request.

## Architecture

### Auth Store (`src/stores/auth.ts`)

Pinia store managing auth state:

- **State:** `user`, `initialized`, `loading`, `error`
- **Computed:** `isAuthenticated`, `isAdmin`, `isDemo`, `displayName`, `emailVerified`
- **Actions:** `initialize()`, `login()`, `loginAsDemo(corpus)`, `logout()`, `expireSession()`, `register()`, `updateDisplayName()`,
  `clearError()`, `$reset()`

`logout()` and `expireSession()` end with a full page load of the sign-in page (`hardNavigate()` in
`src/utils/hardNavigate.ts`), not a router push. A page load is the one reset that empties every Pinia store and
module-level cache, so the next person to sign in on the tab never sees the last one's entries, dashboard or chats.
`expireSession()` reloads only when someone was signed in, and returns whether it did: a 401 with nobody signed in
(the shell's first calls, before the router settles on `/login`) has nothing to clear, and reloading there would
loop.

On app startup, `initialize()` calls `GET /api/auth/me`. If the session cookie is valid, the user
object is populated. If not, the user remains unauthenticated.

### Route Guards (`src/router/index.ts`)

Global `beforeEach` guard:

1. Waits for `authStore.initialize()` on first navigation
2. Public routes (`meta.public: true`) pass through
3. Authenticated users on a public route are bounced to the dashboard, **except** `/verify-email` which stays reachable so a freshly registered user can complete verification while already signed in
4. Unauthenticated users redirect to `/login?redirect=<original-path>`
5. Admin routes (`meta.requiresAdmin: true`) blocked for non-admin users (redirect to dashboard)

### API Client (`src/api/client.ts`)

- All requests include `credentials: 'include'` (sends cookie automatically)
- No bearer token or `Authorization` header needed for web requests
- Global 401 handler: `authStore.expireSession()` reloads the app on `/login?expired=1` when a user was signed in;
  otherwise the router goes there. The handler is registered from `src/main.ts` via `setUnauthorizedHandler()` to avoid a circular import between the API client, the auth store, and the router.
- Demo refresh handler: a 503 whose `error` is `demo_refreshing` calls the handler registered with
  `setDemoRefreshingHandler()` (see "Demo accounts" below). Any other 503 is left to the caller.
- Auth endpoints (`/api/auth/login`, `/api/auth/register`, `/api/auth/me`) are exempted from the global 401 handler — a 401 from these is an expected "bad credentials / not signed in" signal, not an expired session.

There is no `src/api/auth.ts` module — auth-related endpoints are called via
`apiFetch()` directly from the views and the auth store:

- `src/stores/auth.ts` — `/api/auth/me` (GET / PATCH), `/api/auth/login`, `/api/auth/demo`,
  `/api/auth/logout`, `/api/auth/register`
- `src/views/LoginView.vue` — `/api/auth/config`
- `src/views/ForgotPasswordView.vue` — `/api/auth/forgot-password`
- `src/views/ResetPasswordView.vue` — `/api/auth/reset-password`
- `src/views/ApiKeysView.vue` — `/api/auth/api-keys` (GET / POST / DELETE). The create form sends the end of the chosen
  day in the browser's time zone as an ISO instant in `expires_at`; the date picker's `min` is today. The main table lists
  only keys that still work (not revoked, not past `expires_at`), each with a Revoke button. Revoked and expired keys
  (the server returns them too) sit in a closed "Revoked and expired (N)" section whose "Ended" column shows
  "Revoked <date>" or "Expired <date>". After a revoke the page re-reads the list, so the key moves there. The page is
  `max-w-6xl` with a one-line explanation under the heading; with no working key the main table reads "No working
  keys. Generate one to connect a client." In a demo account Generate and Revoke are disabled under a lock line
  ([Demo accounts](#demo-accounts)). Element names: [element-naming.md §1.3](element-naming.md).

### Conditional Layout (`src/App.vue`)

- **Loading state:** Shows spinner while `authStore.initialized` is false
- **Demo refresh:** while `useDemoRefreshStore().refreshing` is true, only `DemoRefreshingView` renders, shell
  and all
- **Public routes:** Rendered without sidebar/header (login, register, etc.)
- **Authenticated routes:** Rendered inside `DefaultLayout`

## Routes

### Public Routes (no auth required)

| Path | Component | Purpose |
|------|-----------|---------|
| `/login` | LoginView | Email + password login |
| `/register` | RegisterView | Self-service registration |
| `/forgot-password` | ForgotPasswordView | Request password reset |
| `/reset-password` | ResetPasswordView | Set new password from email link |
| `/verify-email` | VerifyEmailView | Verify email from link |

### Protected Routes (auth required)

All existing routes (dashboard, entries, search, entities, jobs, settings) plus:

| Path | Component | Purpose |
|------|-----------|---------|
| `/api-keys` | ApiKeysView | Manage personal API keys |

### Admin Routes (admin only)

Mounted under `AdminLayout` (renders the page header + a five-tab bar with an
embedded `<RouterView/>`). Gated by `meta: { requiresAdmin: true }` and the
router's `beforeEach` guard against `useAuthStore.isAdmin`.

| Path | Route name | Component | Purpose |
|------|------------|-----------|---------|
| `/admin` | `admin-overview` | AdminOverview | Health card, cost-per-1k-words estimates, quick links |
| `/admin/users` | `admin-users` | AdminDashboard | List users with stats; toggle `is_active` |
| `/admin/runtime` | `admin-runtime` | AdminRuntimeView | Runtime feature flags + processing-pipeline cards |
| `/admin/pricing` | `admin-pricing` | AdminPricingView | Per-model pricing rows that drive cost estimates |
| `/admin/server` | `admin-server` | AdminServerView | Live-reload button (mood dimensions) |
| `/admin/moods` | `admin-moods` | AdminMoodsView | Read-only inspector for the active mood-dimension config |

## Header Changes

- Admin link visible only to `authStore.isAdmin` users
- Sign out button
- User display name shown

## Sidebar Changes

- API Keys navigation item (all authenticated users)
- Admin navigation item (admin users only)

## Demo accounts

A demo account (`user.is_demo`) is one login shared by many visitors, reset every night, and read-only (server:
`server/src/journal/demo_policy.py`, `server/docs/auth.md`). The server refuses every write except logout and the
appearance preferences with 403 `demo_locked`; the webapp shows those controls locked rather than letting a visitor
hit the error
(mockup `brand/design-system/mockups/261201-per-user-settings-and-demo`, picks 5a-A, 5b-B and 5c; design-system
cards Banner and Locked).

- **Try the demo:** when `GET /api/auth/config` lists `demo_accounts`, `LoginView` shows a secondary "Try the demo"
  button under Sign in (`data-testid="try-demo"`). Pressing it shows one ChoiceButton per diary
  (`demo-choice-<corpus>`, the account's name and a line from `DEMO_LINES`) and the note "Read only. Other visitors
  use it too, and it resets every night." A choice calls `loginAsDemo(corpus)` (`POST /api/auth/demo`, no password)
  and goes on like a sign-in. Mockup `brand/design-system/mockups/261204-try-the-demo`, option B.
- **Server unreachable:** when `GET /api/auth/config` fails (the API is down or returns 5xx), `LoginView` shows
  "Couldn't reach the server, so you can't sign in right now. Reload the page in a few minutes to try again." in the
  error message's box, on the error roles (`data-testid="server-unreachable"`, `role="alert"`). Register and Try the
  demo stay hidden. Before 2026-12-05 the page showed a plain form with no sign of the outage.
- **Banner:** `DemoBanner` (in `DefaultLayout`, above the sidebar and header) reads "Demo account. Other visitors
  use it too, and it resets every night." on every page. Not dismissible.
- **Locked, not hidden:** the sidebar's New Entry, Conversations and API Keys links and the Notifications, Fitness
  and Maintenance tabs carry a padlock (`LockIcon`). Their pages open; a `LockLine` says what is locked and where it
  can be done, and the controls are disabled at 50% opacity (in `<fieldset disabled>` on the Settings tabs). On
  Profile the name's Edit and the pronoun choices are disabled. Context files are readable (the text box is
  read-only) but Add, Save and Delete are disabled. Appearance stays open: the server allows it.
- **Read-only journal:** lock lines on New entry, the entry editor (read-only text; the date heading opens no editor
  and the unconfirmed-date pill is disabled and faded), conversations (Send disabled),
  entities and storylines; `DraftBlock` and `ChapterReader` take a `locked` prop, and the reader does not mark
  chapters read. Search runs as usual, but a question-shaped query shows a lock line instead of requesting a written
  answer.
- **Refreshing page:** during the nightly maintenance window the server answers a demo account's data routes with
  503 `{"error": "demo_refreshing", "message": "This demo is refreshing. Try again in a few minutes."}` (W16). The
  client calls `useDemoRefreshStore().markRefreshing()`, and `App.vue` shows `DemoRefreshingView`: "This demo is
  refreshing", a Try again button, and a check by itself every minute. A check is `GET /api/users/me/preferences`;
  when it answers, the page reloads, so every view fetches the restored account. `GET /api/auth/me` and logout must
  stay open during the window, so the session check never mistakes a refresh for a signed-out user. The window and
  the nightly reset: [`../../docs/demo-accounts.md`](../../docs/demo-accounts.md).

