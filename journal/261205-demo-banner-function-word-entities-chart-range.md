# Demo banner copy, "The" entities, and the partial first chart bucket

> Purpose: record three demo-account fixes made on 2026-12-05 and why each took the shape it did.

## 1. Banner copy

The owner asked for "Demo account. Other visitors use it too. It resets at midnight." The reset runs at 03:00
Amsterdam time (`DEMO_MAINTENANCE_HOUR` defaults to 3 and prod's container zone is `Europe/Amsterdam`). The owner
chose to keep 03:00 and change the copy to match: "It resets at 3am Amsterdam time." The sign-in page's line uses the
same wording. "Amsterdam time" holds in summer and winter, where "CET" would be wrong half the year.

## 2. Entities named "The"

Prod held 10 entities whose whole name was a function word: 5 "The" and 1 "And" for Pepys, 3 "The" for Dorothy, and
1 "The" in the owner's account.

**Cause.** The model sometimes gives a name that isn't in its quote ("The Plague" with "Great fears of the
sickenesse"). `_longest_canonical_substring_in_quote` cut the name down to its longest token span found in the quote.
"The" is 3 characters and passed the minimum length. The sanity sweep then checked that the name appears in a quote,
which "the" almost always does. Each later failed "The …" name of the same type resolved to the existing "The" entity,
so one "The" place had 41 mentions and aliases such as "office", "the Exchange" and "Cockpitt".

**Fix.**
- The repair skips any candidate that ends in a function word (`FUNCTION_WORDS` in `services/entity_naming.py`). A
  name with nothing else in the quote is flagged for quarantine.
- The sanity sweep treats a name made only of function words as unsupported.
- `journal purge-function-word-entities` deletes the existing ones.

**Cleanup.** The owner chose deletion over quarantine. A plain delete would not survive the night: the demo cycle
restores the last snapshot before it publishes. So for a demo account the command rewrites the snapshot straight after
the delete. `storyline_entities` has no `ON DELETE CASCADE`, so the command removes a storyline's anchor on a deleted
entity first. Pepys's "The plague year" storyline was anchored on the "The" topic through its alias "plague". After
the purge, that anchor is re-pointed by hand to the real "The Plague" topic.

## 3. Partial first bucket on dashboard charts

"Last 6 months" on Sat 5 Dec 2026 starts on Fri 5 Jun. The week of 1 Jun then counted only Fri–Sun, 3 entries, while
the 1-year chart counted the same week whole (7). The counts were right but the bucket was partial. The chart grids
already snapped to period starts, but the fetch `from` didn't. `binnedRangeToDates` moves `from` back to the bucket
start for the writing-stats, mood-trends and entity-trends fetches. The heatmap fetch starts on the Monday of its first
column. Unbucketed totals (word-count distribution, entity distribution, mood correlation) still use the exact range.
