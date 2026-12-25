# The demo accounts publish one entry every 5 days

> Purpose
>
> Records what the demo accounts cost, why a less frequent cycle alone would not have cut it, and what changed.

## 1. What the demo cost

Read from `jobs.cost_usd` in production on 2026-12-25:

- **Ongoing:** $6.76 for the 18 nights of 8-25 December, about $11 a month. Storyline updates were 57%, entity
  extraction 29%, mood scoring 13%. A night with nothing to publish made no model calls.
- **Backfill:** $51.62 on 1-3 December, the bulk of the $59.17 the Anthropic Console shows for those days (#125).
- `jobs.cost_usd` leaves out cached prompt tokens (`usage.record_anthropic` reads only `input_tokens` and
  `output_tokens`), so real spend is somewhat higher.
- The logs since 15 December show no demo sign-in.

## 2. The decision

- John suggested refreshing every 5 days instead of daily. The cost follows the entries published, not the cycles, so
  the same entries in batches of five would have cost about the same.
- Rewriting each storyline once per batch would have saved about 30% (replayed on the same 18 nights).
- Publishing one entry every 5 days saves about 80%. John picked this one.

## 3. What changed

- `DEMO_FEED_EVERY_DAYS` (default 5, in the code, so no infra change) is the gap between published entries.
- `due_entries` counts from the latest published day instead of looking for every unpublished one. Lowering the setting
  later therefore does not publish, and bill for, the days skipped in between.
- The nightly reset at 03:00 is unchanged, so the banner's "resets at 3am Amsterdam time" stays true.
- A new account's backfill uses the same gap.
