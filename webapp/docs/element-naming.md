# 1. Element naming convention (`data-testid`)

This webapp identifies significant DOM elements with the **`data-testid`**
attribute. It is the single, canonical way to name an element — for tests,
for browser/devtools targeting, and for referring to a part of the UI
precisely in conversation ("the draft block" → `[data-testid="draft-block"]`).

We deliberately do **not** add `id` attributes for this purpose. `id` must be
unique per document, so repeated elements (chips, list rows, table rows) can't
carry a static one; `data-testid` has no such restriction and already covers the
whole app (600+ usages). One vocabulary, no second system to keep in sync.

## 1.1 Rules

- Use `data-testid="kebab-case-name"` (not the short `data-test=` — that legacy
  spelling was standardized away in the storylines files).
- Name **areas, panels, toolbars, and named action buttons** — the things you'd
  point at when describing the page. Don't blanket every element.
- For repeated elements, give the **container** a stable name and let the
  repeated item share one (e.g. `chapter-chip` on each chip); disambiguate by
  position or by interpolating an id into the attribute
  (`:data-testid="`anchor-editor-remove-${entity.id}`"`).
- The Vitest suite selects on `data-testid`, so renaming one means updating its
  selectors in the same change.

## 1.2 Storylines detail view (`/storylines/N`) — key names

Reference map for `StorylineDetailView.vue` after the 2026-06-15 layout change
(chapters moved from a left rail to a horizontal `flex-wrap` strip below the
anchors row, so the two-panel reader uses the full width):

| `data-testid`                          | Element                                              |
| -------------------------------------- | ---------------------------------------------------- |
| `storyline-detail-view`                | Page root                                            |
| `storyline-meta`                       | Meta strip (anchors, last-generated, citation count) |
| `storyline-anchors`                    | Anchors chip row                                     |
| `chapters-bar`                         | Chapters section (heading + add + strip)             |
| `chapter-strip`                        | The wrapping row of chapter chips                    |
| `chapter-chip`                         | One chapter chip (wraps button + badge + edit menu)  |
| `chapter-rail-item`                    | A chapter's select button                            |
| `chapter-generating`                   | Per-chapter "generating…" badge                      |
| `add-chapter`                          | "+ Add chapter" button                               |
| `storyline-reader`                     | Two-panel reader container                           |
| `narrative-panel`                      | Narrative panel                                      |
| `chapter-reader-<id>`                  | One published chapter in the reader                  |
| `chapter-toc` / `toc-item-<id>`        | Chapter table of contents                            |
| `draft-block` / `draft-refresh-button` | The in-progress draft chapter                        |
| `delete-button`                        | Header delete action                                 |

## 1.3 API keys view (`/api-keys`) — key names

Reference map for `ApiKeysView.vue` after the 2026-11-12 layout change (working keys in the main table, revoked and
expired keys in a closed section below). The form fields keep plain `id`s (`key-name`, `key-expiry`) because their
`<label for>` needs them.

| `data-testid`               | Element                                                   |
| --------------------------- | --------------------------------------------------------- |
| `api-keys-page`             | Page root                                                 |
| `api-keys-intro`            | One-line explanation under the heading                    |
| `api-keys-active`           | Table of working keys                                     |
| `api-keys-active-empty`     | "No working keys" line, when every key is revoked/expired |
| `api-keys-inactive`         | The closed "Revoked and expired (N)" `<details>`          |
| `api-keys-inactive-summary` | Its summary line                                          |
| `api-key-row-<id>`          | One key's row (in either table)                           |
| `api-key-revoke-<id>`       | A working key's Revoke button                             |
| `api-key-revoked-<id>`      | "Revoked <date>" in the Ended column                      |
| `api-key-expired-<id>`      | "Expired <date>" in the Ended column                      |
| `api-keys-generate`         | The Generate New Key button                               |
| `api-keys-locked`           | The lock line, in a demo account                          |
| `api-keys-empty`            | "No API keys" line, when the account has none             |

## 1.4 Sidebar brand and Settings → Appearance — key names

Added 2026-11-26 with the app icon and the accent-colour setting:

| `data-testid`             | Element                                                               |
| ------------------------- | --------------------------------------------------------------------- |
| `sidebar-home-link`       | Sidebar header link: the logo and the app title                       |
| `app-logo`                | The app icon drawn by `AppLogo.vue`                                   |
| `app-logo-tile`           | The logo's accent-coloured tile                                       |
| `settings-tab-appearance` | The Appearance tab button                                             |
| `appearance-section`      | The Appearance tab's section                                          |
| `appearance-accent`       | The accent-colour card                                                |
| `accent-option-<id>`      | One swatch (`violet`, `green`, `emerald`, `blue`, `rose`, `graphite`) |
| `appearance-status`       | The save status line ("Saved", or what to do when it fails)           |

## 1.5 Settings → Context files, pronouns and demo mode — key names

Added 2026-12-01 (Stage D of the demo-accounts run, W13 and W14):

| `data-testid`                  | Element                                                   |
| ------------------------------ | --------------------------------------------------------- |
| `settings-tab-context`         | The Context files tab button                              |
| `context-section`              | The Context files tab's section                           |
| `context-files-settings`       | `ContextFilesSettings` root                               |
| `context-files-empty`          | "No context files yet", with the starters                 |
| `context-files-starter-<name>` | A starter button (`people`, `places`, `glossary`)         |
| `context-files-card`           | The card holding the files                                |
| `context-files-usage`          | "X KB of 100 KB used"                                     |
| `context-files-add`            | The Add a file button                                     |
| `context-files-full`           | Why Add is off when the account is at its cap             |
| `context-files-locked`         | The lock line, in a demo account                          |
| `context-files-loading`        | The loading line                                          |
| `context-files-load-error`     | The load failure                                          |
| `context-files-retry`          | Try again after a load failure                            |
| `context-files-create-error`   | Why a starter file could not be added                     |
| `context-file-row`             | One file's row                                            |
| `context-file-toggle`          | The row's header button, which opens and closes it        |
| `context-file-editor`          | The open file's text box                                  |
| `context-file-error`           | Over the cap, or the server's message after a failed save |
| `context-file-saved`           | "Saved" after a save                                      |
| `context-file-save`            | Save changes                                              |
| `context-file-delete`          | Delete file (opens the confirmation)                      |
| `context-file-delete-confirm`  | Delete file in the confirmation                           |
| `context-file-name-input`      | The name box in Add a context file                        |
| `context-file-name-error`      | A taken or invalid name                                   |
| `context-file-add-confirm`     | Add file in the dialog                                    |
| `pronouns-field`               | `PronounsField` root, on Profile                          |
| `pronouns-<she\|he\|they>`     | One choice                                                |
| `pronouns-saved`               | "Saved" after a pick                                      |
| `pronouns-error`               | A failed save                                             |
| `pronouns-sample`              | The sample chapter line                                   |
| `profile-locked`               | Profile's lock line, in a demo account                    |
| `notifications-locked`         | Notifications' lock line, in a demo account               |
| `fitness-locked`               | Fitness' lock line, in a demo account                     |
| `demo-locked-controls`         | The `<fieldset>` that disables a locked tab's controls    |
| `lock-icon`                    | A padlock (`LockIcon.vue`)                                |
| `demo-banner`                  | The demo strip above the shell                            |

Added 2026-12-02 (read-only demo accounts, W21): the lock lines a demo account sees in the journal itself.

| `data-testid`           | Element                                                        |
| ----------------------- | -------------------------------------------------------------- |
| `create-entry-locked`   | New entry's lock line                                          |
| `entry-edit-locked`     | The entry editor's lock line                                   |
| `answer-locked`         | Search's lock line, in place of a written answer to a question |
| `conversations-locked`  | The conversation list's lock line                              |
| `conversation-locked`   | One conversation's lock line                                   |
| `conversation-send`     | A conversation's Send button (disabled in a demo account)      |
| `entities-locked`       | The entity list's lock line                                    |
| `entity-locked`         | An entity's lock line                                          |
| `storylines-locked`     | The storyline list's lock line                                 |
| `storyline-locked`      | A storyline's lock line                                        |
| `jobs-locked`           | Settings → Maintenance's lock line                             |
| `demo-refreshing`       | The page shown while a demo account refreshes                  |
| `demo-refreshing-retry` | Its Try again button                                           |

## 1.6 Sign-in page (`/login`) — key names

Reference map for "Try the demo" in `LoginView.vue` (2026-12-04, mockup `261204-try-the-demo`, option B). The email and
password fields keep plain `id`s (`login-email`, `login-password`) because their `<label for>` needs them, and the
choices keep `id="demo-choices"` because the button's `aria-controls` names it while they are shown.

| `data-testid`          | Element                                                               |
| ---------------------- | --------------------------------------------------------------------- |
| `server-unreachable`   | The notice shown when `GET /api/auth/config` fails                    |
| `demo-section`         | The demo block; absent when the server lists no demo accounts         |
| `try-demo`             | The "Try the demo" button that shows and hides the choices            |
| `demo-choices`         | The shown choices and the shared-and-resets note                      |
| `demo-choice-<corpus>` | One diary's ChoiceButton (`demo-choice-pepys`, `demo-choice-dorothy`) |
