# New entry's date defaults to the local date

A follow-up to `261206-dashboard-local-today.md` (#112), which listed this as not done.

`CreateEntryView.vue` set the date picker's default with `toISOString().slice(0, 10)`, the UTC
date, so an entry started between 00:00 and 01:00 CET (02:00 CEST) defaulted to yesterday. It now
uses `todayIso()` from `utils/dateRange.ts`.

The old test computed "today" the same UTC way, so it could never catch this. The new test sets
`TZ=Europe/Amsterdam`, freezes the clock at 00:30 CET on 7 Dec 2026 and expects `2026-12-07`; it
failed with `2026-12-06` before the fix.

Still on the UTC date, outside this change: `stores/fitness.ts` (the Garmin sync's "today") and
`AdminPricingView.vue` (a price's `last_verified` stamp).
