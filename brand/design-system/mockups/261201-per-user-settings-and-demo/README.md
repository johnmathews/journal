# Per-user settings and the demo account

**Question:** how should the five screens of the demo-accounts work look: Settings → Context files,
Mood facets and Name capitals, the author's pronouns, and the demo account (banner, locked parts,
the "refreshing" page)? The shell, the existing tabs and every colour stay as they are: each screen
is built from the existing roles, and nothing here proposes a new token.

**Status:** decided 2026-12-01 (see Decision). Built in Stage D (W13, W14).

**Link:** https://claude.ai/artifact/BA3Y8cFypHNG8xLgRvynTE

Work unit W12 of the run in `.engineering-team/runs/manual-20261130T223505Z/` (improvement plan
§3, decisions D2, D3, D7). W13 (the four settings) waits for questions 1 to 4; W14 (demo mode)
waits for question 5. The server side each screen sits on: W8 (context files, 32 KB a file, 100 KB
an account), W9 (mood facets, at most 12), W10 (name capitals), W11 (pronouns), W4 and W16 (demo
locks, the nightly 503 "refreshing" window).

Every screen is drawn at desktop width and at phone width (390px) in light and dark. Sample data is
Samuel Pepys's and Dorothy Wordsworth's real diaries, the two demo accounts, so no owner data
appears.

## 1. Context files

**Status:** Picked 1b-B, one tab (see Decision). Variants: 1a-A "A tab for each", 1a-B "One “Your journal” tab";
1b-A "Files beside the editor", 1b-B "One row per file, opening in place".

1a, where the three new settings sit:

- **1a-A. A tab for each.** Context, Moods and Names after Profile: eight tabs, each deep-linkable
  (`/settings#context`). One more than the Tabs card's "four to seven", so the card changes to
  allow eight. (Recommended: each is a whole editor, and one tab per job keeps each short.)
- **1a-B. One "Your journal" tab.** All three as stacked cards with jump links; six tabs. Long: the
  file editor and ten facets sit above the names.

1b, the list of files and its editor:

- **1b-A. Files beside the editor.** List left (selected file in `accent-tint`), editor right; on a
  phone, two screens with "All files" to go back. Quick to flick between files.
- **1b-B. One row per file, opening in place.** One card, a row per file, one open at a time. Same
  layout at every width, matches the stacked cards of Maintenance. (Recommended: one layout to
  build and test, and it reads well on a phone.)

Shared states, drawn in 1b-B: no files yet (what context files do, "Add a file", starters people /
places / glossary), a file over 32 KB ("This file is over 32 KB. Shorten it to save.", Save
disabled), the account at 100 KB ("Add a file" disabled, with the reason), adding a file whose name
is taken, and the delete confirmation ("Journal stops using these names when it reads new pages
and voice notes. Entries it has already read keep their text.").

## 2. Mood facets

**Status:** Dropped (facets stay universal). Variants: A "Grouped list, each facet edited in a dialog", B "One
table, edited in place, saved once".

- **A. Grouped list, each facet edited in a dialog.** Facets under their groups (as the dashboard's
  chips), tags for "Upside down" and "On at first", arrows to reorder. Each facet saves from its
  own dialog; a note at the top then asks once "Rescore your 334 past entries too?" and stays until
  answered. (Recommended: mirrors the dashboard, and one question covers a run of edits.)
- **B. One table, edited in place, saved once.** Switches and group in view for every facet,
  changes marked in the margin, "Save facets" saves them together and a dialog asks about
  rescoring. Cards with a held save bar on a phone.

Both show "10 of 12 facets"; at 12, "Add facet" is disabled with "That's the most a journal can
have. Remove a facet to add another." The dialog's ID line says the facet's name is fixed once it
has scores.

## 3. Name capitals

**Status:** Dropped (names stay title case). Variants: A "Yours on top, built-ins folded below", B "One list,
each name marked".

The screen is called "How names are written" (tab "Names"), not "entity casing".

- **A. Yours on top, built-ins folded below.** An add row and a short editable table of the
  account's names; the 104 built-ins read-only under a search, folded. (Recommended: what can be
  changed is never mixed with what can't.)
- **B. One list, each name marked.** Every name in one searchable list tagged "Yours" or "Built
  in"; "Change" on a built-in makes it yours and says what it replaces.

## 4. Author pronouns

**Status:** Picked A. Variants: A "Three choices with a sample sentence", B "A line in
the profile list, edited like the name".

Both live on the Profile tab under the display name, whose help line changes to "Your full name.
Journal uses it to tell which person in your entries is you, and to name you in storyline
chapters." The pronouns line: "Storyline chapters are written about you by name, with these
pronouns. Chapters written from now on use them. Chapters already written keep their wording."

- **A. Three choices with a sample sentence.** she / he / they as radio buttons, saved on pick like
  the accent; a sample chapter line follows the pick. (Recommended: shows what it affects.)
- **B. A line in the profile list.** "she/her" with "Edit", then a select with Save and Cancel,
  exactly like the display name.

## 5. Demo account

**Status:** Picked 5a-A, 5b-B and 5c. Variants: 5a-A "A strip across the top of every page", 5a-B "A
“Demo” tag, and a card on the dashboard"; 5b-A "Locked parts disappear", 5b-B "Locked parts stay,
faded, with a lock"; 5c one design.

The brief's "Demo account: resets every night" is reworded to say the other thing a visitor must
know, that the login is shared: "Demo account. Other visitors use it too, and it resets every
night."

- **5a-A. A strip across the top of every page.** One line in `accent-tint`, not dismissible.
  (Recommended: nobody misses that edits are shared and temporary.)
- **5a-B. A "Demo" tag and a dashboard card.** A tag beside the name in the header, and a card that
  explains the account ("It holds Samuel Pepys's diary, replayed on this year's dates…") with
  "Hide this". Looks like the real app in a screenshot.
- **5b-A. Locked parts disappear.** As W14 plans: no API Keys link, no Notifications or Fitness
  tab, no Edit on the name, the pronoun as text, and one line on Profile: "The demo account's
  profile is fixed. Everything on the other tabs you can change, and it resets every night."
  (Recommended: nothing on screen is a dead end.)
- **5b-B. Locked parts stay, faded, with a lock.** Tabs and the API Keys link keep a lock icon;
  locked controls are disabled (50%) with "Locked in the demo account. In your own account…".
  Shows visitors that Garmin, Strava and notifications exist.
- **5c. While the demo refreshes.** The whole page, shell included, becomes one card: "This demo is
  refreshing" / "Try again in a few minutes. Each night the demo goes back to its starting point
  and adds the day's diary entry. You stay signed in." with "Try again", and "This page also
  checks by itself every minute" (the automatic retry is a proposal for W14).

## Measured

Every new pairing passes in both themes (measured on the page): selected file and rescore note
`accent-tint-ink` on `accent-tint` 4.8 / 5.6:1; meter fill `ink-secondary` on `panel` 7.6 / 8.4:1
and on its `line` track 6.1 / 5.9:1; over-cap `error-ink` on `panel` 5.7 / 5.6:1; tags and table
heads `ink-secondary` on `tile` 7.2 / 5.9:1; choice edge `control-border` on `panel` 4.8 / 3.0:1;
changed-row mark and the demo card's edge `accent-fg` on `panel` 3.7 / 4.0:1 (violet). Known misses
the screens inherit, unchanged: white on the violet button (3.7:1) and the danger button (2.9:1).

## Gaps in the design system

Nothing here invents a token; these are things the screens need that the system doesn't have yet.

- **Tabs card:** allows four to seven tabs; 1a-A needs eight.
- **No meter / progress bar card.** Drawn as a 6px `line` track with an `ink-secondary` fill
  (`error-ink` over the cap), with the number always in words beside it.
- **No banner card.** 5a-A's strip reuses the `accent-tint` note decided for the dashboard
  (261127-dashboard-empty-state, C); a page-wide band is a new use of it.
- **No neutral tag.** "Upside down", "Built in" and "Demo" borrow the StatusBadge's queued look
  (`ink-secondary` on `tile`), which is a status colour pairing; "Yours" borrows its running look.
- **No radio, table, list-row-with-actions, master-detail or empty-state-with-actions cards.**
  Radios follow `.form-radio` from `utility-patterns.css`; the table follows the admin tables.
- **No locked or read-only state** beyond "disabled fades to 50%", and no lock icon (5b-B).
- **No icon button card** (reorder arrows, remove ×). Remove icons are drawn in `ink-secondary`
  rather than today's red-400, which is a known miss (2.6:1).
- **Form labels** have no role (today gray-700 / gray-300); drawn in `ink-secondary`.
- **The danger button** has no token (red-500, 2.9:1), used in the delete dialog as the Button
  card shows it.

## Questions for the server side

- **Upside-down labels.** Today the chart shows "physically fresh" for physical fatigue from a
  webapp constant. W9 stores only `display_inverted`, so the mockup labels an inverted facet with
  its low end, which for the fatigue facets reads "absence of bodily depletion". Either rename
  those low ends, or W9 adds a display label.
- **Facet IDs.** The mockup assumes a facet's `name` (its ID) is fixed once it has scores, since
  renaming would orphan them.
- **Respelling saved names.** W10 applies new capitals only to names found from now on (the CLI can
  renormalise). The screen says so; a "respell saved names" button would need a route.
- **The rescore count** ("334 past entries") needs the account's entry count on the facets page.

## Decision

The owner's picks, 2026-12-01 (recorded in the run's improvement plan, §7):

- **Q1 Context files:** one new tab, "Context files", after Profile (1a-A reduced to one tab, since
  Q2 and Q3 were dropped); one row per file, opening in place (**1b-B**, recommended). Built
  without "Rename": the server has no rename route.
- **Q2 Mood facets and Q3 Name capitals: dropped.** Mood facets stay universal by design, and names
  stay title case with the shared exceptions list (W9 and W10 abandoned on purpose).
- **Q4 Pronouns: A**, three choices with a sample sentence, saved on pick (recommended).
- **Q5 Demo account:** the strip on every page (**5a-A**, recommended); locked parts **stay,
  faded, with a lock (5b-B)**, which differs from the recommendation; the refreshing page as drawn
  (5c), with the automatic retry once a minute.

The gaps this needed in the system became two cards: **Banner** (the strip) and **Locked** (the
padlock, the lock line and the faded controls). The other gaps listed above stay open.

## Rounds

- **1, 2026-12-01:** the first options, all five questions.
