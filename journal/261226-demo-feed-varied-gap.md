# The demo entries are no longer evenly spaced

> Purpose
>
> Records why the gap between demo entries varies, and what it does to the cost.

An entry's date is the day it is published, so one entry every 5 days ([yesterday's change](261225-demo-feed-every-5-days.md))
would have put Pepys's entries exactly 5 days apart. John asked for natural-looking dates at no extra model cost.

- **The gap now varies from 3 to 8 days** around `DEMO_FEED_EVERY_DAYS` (`gap_after` in `feed.py`). It is a hash of the
  diary and the day, not a random draw: the schedule needs no stored state, is the same after a restart, and differs
  between the two accounts.
- **A turn on a day the diary has nothing for is skipped**, instead of taking the diary's next day. John suggested
  this. It mostly affects Dorothy.
- **Cost:** 3 to 8 averages 5.5, not 5, so there are fewer entries. Simulated from 2026-12-25 to the end of 2027 at the
  recorded cost per entry:

| Schedule | Pepys entries | Dorothy entries | Cost a month |
| -------- | ------------- | --------------- | ------------ |
| Fixed 5  | 74            | 67              | $2.35        |
| Varied   | 68            | 53              | $2.06        |

- Dorothy's longest gap in that period is 28 days, where skipped turns meet the holes in her diary.
- `DEMO_FEED_EVERY_DAYS=1` is still exactly daily.
- A test fails if the varied schedule ever publishes more than the fixed one would have.
