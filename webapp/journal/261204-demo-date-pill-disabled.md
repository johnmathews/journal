# Demo date pill looks disabled (#87)

## What changed

In a demo account the entry page's `unconfirmed-date-pill` was disabled (`:disabled="locked"`) but kept full
colour, a pointer cursor and its hover colour, so it looked clickable and did nothing.

It now carries the design system's disabled rule, `disabled:opacity-50 disabled:cursor-not-allowed` (Button
card; the Locked card's "disabled, at 50% opacity"), plus `disabled:hover:` classes that hold the background
still. The issue suggested a default cursor; the system's rule is `not-allowed`, used by every other disabled
control in the webapp, so the pill follows it. No mockup: the pattern was already decided.

## Tests

`EntryDetailView.spec.ts`, "shows the unconfirmed-date pill disabled and faded (#87)": failed before the change
(classes missing), passes after.
