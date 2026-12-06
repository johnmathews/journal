# Writing Consistency heatmap: a range wider than the tile

## What was wrong

The heatmap sized its window to the tile: a half-width tile held about 31 weeks of 18px cells.

- "Last year" built all 53 weeks, but the grid sat in an `overflow-hidden` box, so the newest
  22 weeks (about five months) were clipped off the right. The subtitle still said 12 months.
- "All time" has no range start, so the window fell back to the weeks that fit (about seven
  months) and never reached the first entry.

Both showed on the Pepys demo and on every account.

## Decision

Mocked up as `brand/design-system/mockups/261206-heatmap-range` with three options: scroll at
18px (A), shrink then scroll (B) and draw only the newest weeks that fit (C). The owner picked
**B** on 2026-12-06. Recorded in `brand/design-system/project/foundations.md`.

## What changed

- `src/utils/heatmapLayout.ts` holds the layout as pure functions of dates and widths:
  - the fetch window: everything for "All time"; for any other range, from its first Monday
  - the grid window: "All time" starts on the first entry's Monday
  - the cell size: 18px down to a 10px floor
- `CalendarHeatmap.vue` measures its own width. The weeks sit in a horizontal scroller that
  opens at the newest week, with the day labels pinned and a fade on the scrolled edge. For
  "All time" the subtitle says "since <first entry's month>".
- The grid is built as precomputed week columns. Each cell used to run `cells.find()` three
  times, which was quadratic in days and would have been slow now that "All time" draws every
  week.

## Tests

The failing tests came first, with the clock frozen at Sun 6 Dec 2026. The view test
reproduced the "All time" bug exactly: it fetched from `2026-04-27`, the weeks that fit. The
component tests fake the tile width by mocking `useElementSize`, because happy-dom has no
layout.

## Seen running

Checked on the local stack (`dev@local.dev`, entries from June 2025 to April 2026). At a
1440px window the half-width tile has 474px for weeks, so even "Last year" needs the 10px floor
plus a scroll there. A year fits without scrolling only when the tile has about 666px of
content.

The owner looked at it on the local stack and kept the 10px floor (confirmed: "lgtm").

## What is deliberately not done

- The floor stays at 10px, so on a 1440px window "Last year" in a half-width tile still
  scrolls. A year would fit there only at 7px cells.
- Two older defects the review turned up are filed as #112 and not fixed here: `rangeToDates`
  takes "today" as the UTC date, and `loadCalendarHeatmap` doesn't drop out-of-order responses.
- No dashboard map was added to `docs/element-naming.md`, because it has never had one. The new
  test IDs are `dashboard-calendar-scroll` and `dashboard-calendar-week`, and
  `dashboard-calendar-grid` now marks the week columns.
