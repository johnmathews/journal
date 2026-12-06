# Fitness "All time" and pricing stamps use the local date

The last two UTC-date sites listed in `261206-new-entry-local-date.md`.

1. **Fitness "All time" window.** `stores/fitness.ts` `dateWindow` falls back to an explicit
   `1970-01-01` to today window, because the fitness endpoints don't take `null`. "Today" was the
   UTC date, so from 00:00 to 01:00 CET (02:00 CEST) the window ended yesterday and today's
   activities and wellness dropped out. The other ranges already ended on the local date through
   `rangeToDates` (#112).
2. **Pricing "last verified".** `AdminPricingView.vue` stamped a saved price with the UTC date,
   so a price checked just after midnight was recorded as checked the day before.

Both now use `todayIso()`. Each has a test that sets `TZ=Europe/Amsterdam` and freezes the clock
at 00:30 CET on 7 Dec 2026; both failed with `2026-12-06` before the change.

What's left of `toISOString().slice(0, 10)` in `src/` (`bins.ts`, `heatmapLayout.ts`, the
fitness weekly buckets in `FitnessView.vue`) formats dates parsed as UTC midnight: arithmetic on
calendar dates, not a reading of "today", so it stays.
