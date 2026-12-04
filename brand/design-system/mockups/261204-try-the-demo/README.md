# Try the demo on the sign-in page

**Question:** where and how the sign-in page offers the two demo accounts (Samuel Pepys and Dorothy
Wordsworth), so a visitor opens one with a single click and no password. The sign-in form, its
colours and the copy above it stay as they are; "Sign In" becomes "Sign in" (voice.md), since the
screen is being touched.

**Status:** decided 2026-12-04 (see Decision).

**Link:** https://claude.ai/artifact/FNL3HtXhx4N5V6yz9qtguT

Pressing a diarist calls `POST /api/auth/demo` (new, no password) and opens the dashboard. During
the nightly refresh it lands on the existing "This demo is refreshing" page. The choices appear only
when `GET /api/auth/config` lists demo accounts, so dev and other installs show nothing new.

## Options

- **A. Two diarists under the form.** An "or try the demo" divider under Sign in, then Samuel Pepys
  ("London, 1660 to 1669") and Dorothy Wordsworth ("The Lake District, 1798 to 1803") side by side,
  stacked on a phone, and the note "Read only. Other visitors use it too, and it resets every
  night." (Recommended: both diaries in view, one click, nothing hidden.)
- **B. One "Try the demo" button that opens the choice.** A secondary button under Sign in; pressing
  it shows the two diarists in place with a longer line each. The card stays as quiet as today until
  someone asks; costs a second click.
- **C. A second card under the sign-in card.** The sign-in card unchanged; a separate "Try the demo"
  card with a heading, a lead-in line and the two diarists. Most inviting, most room.

## Measured

Every pairing is an existing role, measured on the page: choice edge `control-border` on `panel`
4.8 / 3.0:1; diary line and note `ink-secondary` on `panel` 7.6 / 8.4:1, and on hover `tile`
7.2 / 5.9:1. Known miss inherited unchanged: white on the violet button (3.7:1).

## Gaps in the design system

- **No choice-card (a button with a title and a line).** Drawn from TextField's edge and the
  secondary button's fill. If picked, it becomes a small card in the system.
- **No "or" divider.** Drawn as two `line` rules around `ink-secondary` text.

## Decision

**B**, picked by the owner on 2026-12-04 ("B. One button, opens"), over the recommended A: one
secondary "Try the demo" button under Sign in that shows the two diarists in place when pressed,
each with its longer line, and the shared-and-resets note. Recorded as D1 in the run's
improvement plan (`.engineering-team/runs/manual-20261204T071631Z/`).

## Rounds

- **1, 2026-12-04:** the first options, A to C.
