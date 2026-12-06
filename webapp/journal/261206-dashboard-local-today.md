# Dashboard ranges end today after midnight; stale heatmap loads dropped

Fixes #112, found while fixing the heatmap range (`261206-heatmap-range.md`).

## What was wrong

1. `rangeToDates` built `to` and `from` with `toISOString().slice(0, 10)`: the UTC date. From
   00:00 to 01:00 CET (02:00 CEST) that is yesterday, so the writing, mood and entity charts
   stopped a day early. The heatmap already used the local `todayIso()`.
2. `loadCalendarHeatmap` wrote whichever response resolved last. Switching ranges quickly could
   leave the heatmap drawing the previous range's days, or an older failure's error.

## What changed

- `rangeToDates` uses `isoDate` from `utils/dateRange.ts`, now exported: the local calendar date.
  `bins.ts` still parses those strings as UTC midnight, which is only arithmetic on calendar
  dates; its header comment now says so.
- `loadCalendarHeatmap` takes a request number; only the latest may write `calendarDays`, the
  error or the loading flag. `reset()` bumps the number, so a response landing after a reset is
  dropped.

## Tests

Written first and seen failing (5):

- The date test sets `process.env.TZ = 'Europe/Amsterdam'` and freezes `now` at 23:30 UTC on
  6 Dec (00:30 CET on 7 Dec). It asserts the zone took effect, so it also bites on a UTC machine
  such as CI. Node re-reads `TZ` when the variable is assigned.
- Four store tests drive two calendar requests by hand-resolved promises: older success after newer,
  older failure after newer success, loading kept while the newer one is in flight, and reset.

## Not done

The same UTC-date pattern sits elsewhere, outside #112: `CreateEntryView.vue` (the new entry's
default date), `stores/fitness.ts` and `AdminPricingView.vue`. The other dashboard loaders have no
stale-response guard either; only the calendar's was reported.
