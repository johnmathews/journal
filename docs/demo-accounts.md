# Demo accounts

> Purpose
>
> How the two public demo accounts work: the diaries they are fed from, the nightly maintenance window that resets
> them, and how an operator sets one up and runs it. Spans the server and the webapp.

## 1. What a demo account is

A demo account is an ordinary user with `users.is_demo = 1`, shared by everyone who opens it. Two run on the
production instance beside the owner's journal, and anyone can open either from the sign-in page with "Try the demo"
(§5):

- **Samuel Pepys**, fed from his diary (1660–1669).
- **Dorothy Wordsworth**, fed from her Alfoxden and Grasmere journals (1798–1803).

A demo account is **read-only**, so a visitor can neither change it nor cost the owner money:

- **Can:** read every entry, entity and storyline, run full hybrid search, and change the accent colour and the page
  layouts.
- **Cannot:** get written answers or chat replies, add, edit or delete anything, upload, refresh storylines, or touch
  the account's settings. Chapters are not marked read. Every refused call answers 403 `demo_locked`.
- **The one paid call** a visitor can make is search (a query embedding and a rerank), which nginx limits per visitor
  ([`webapp/docs/deployment.md`](../webapp/docs/deployment.md)). `server/tests/test_demo_free.py` fails if any other
  route a demo account can call reaches a paid provider.

The rules: [`server/docs/auth.md`](../server/docs/auth.md#demo-accounts). The webapp shows a banner and locks the refused
controls: [`webapp/docs/auth.md`](../webapp/docs/auth.md#demo-accounts). The appearance a visitor picks vanishes
overnight with the rest of the nightly reset.

## 2. The diaries and the dates they land on

The corpora are package data in `server/src/journal/demo/data/` (provenance and hashes in `SOURCES.md`; parsers in
`server/scripts/demo/`). `journal.demo.mapping` decides which entry belongs on which day:

- **Pepys: a weekday-preserving shift.** A Julian diary date plus 131,845 days (18,835 weeks). Julian 1665-01-01, a
  Sunday, lands on Sunday 2026-01-04, so his Sundays stay Sundays, 2026 plays the plague year and the Great Fire falls
  on 2027-09-05. The diary runs out on 2030-06-03 (issue #62).
- **Dorothy: a season-true per-day union.** For each calendar day the candidates are her entries for that month and
  day from any year; the target year picks one in rotation. 290 of 366 days get an entry.

Each account gets **about one entry every 5 days** (`DEMO_FEED_EVERY_DAYS`), counted from its latest published day:

- **The gap varies from 3 to 8 days**, so the dates look like a person's. `gap_after` derives it from the diary and the
  day, so the schedule is the same every night and after a restart, and the two accounts don't move together. The
  average is slightly above 5, so the variation adds no entries and no cost.
- **A turn that falls on a day the diary has nothing for is skipped** until the next turn. Pepys wrote almost daily;
  Dorothy's missing days make some of her gaps longer.
- **Until late December 2026** every diary day from `DEMO_FEED_START` (default **2026-01-01**) was published, so both
  accounts are dense up to then and sparser after.

A published entry is an ordinary text entry (`source_type = imported_text_file`) dated with the target day, and gets
the same mood scoring, entity extraction and storyline checks as one typed into the webapp.

## 3. The nightly maintenance window

`DemoMaintenance` (`server/src/journal/services/demo/maintenance.py`) runs on a daemon thread inside the server. At
`DEMO_MAINTENANCE_HOUR` (server-local time) it runs one cycle per demo account:

1. **Close.** The auth middleware answers the account's requests with 503
   `{"error": "demo_refreshing", "message": "This demo is refreshing. Try again in a few minutes."}` and
   `Retry-After: 60` on every route the demo lock does not already refuse with 403. `GET /api/auth/me` and
   `POST /api/auth/logout` stay open, so visitors stay signed in. Every data route closes and reopens together, which
   the webapp's refreshing page relies on. The cycle waits up to 120 s for requests already running.
2. **Quiesce.** Wait for the account's queued and running jobs.
3. **Restore** last night's snapshot (`services/demo/snapshot.py`): every row of the account's journal tables, with
   its original ids, in one SQLite transaction, then its chunk vectors in ChromaDB.
4. **Seed the glossary.** The account's context files are made identical to the seeds
   (`server/src/journal/demo/seeds/<corpus>/context/`).
5. **Publish** the entries that are due (§2; none on most nights), oldest first, at most one a minute, waiting for
   each entry's jobs before the next. Each is recorded in the account's `demo_feed_ledger`. Then any entry still
   missing its extraction or mood scores (a restart cancels queued jobs, or a refused model call fails them) gets them
   queued again. A demo account's job failures push to no
   one, the owner included ([`server/docs/jobs.md`](../server/docs/jobs.md#demo-accounts)).
6. **Seed storylines.** Each seed storyline (`seeds/<corpus>/storylines.json`) the account lacks is created on the
   entities its anchor names match, and bootstrapped once.
7. **Snapshot and reopen.** The new snapshot replaces the old, which is kept as `.prev`. When the cycle restored or
   published anything, the search cache is cleared just before the account reopens.

A normal night only resets the account: it makes no model calls and takes seconds. A night that publishes takes a few
minutes. The first cycle has no snapshot, so step 5 is the backfill, with the same gaps between entries: 50 to 70 per
account for a year, at most one a minute, with the account closed throughout.

**Cost.** Only publishing costs money: about $0.26 an entry for Pepys and $0.14 for Dorothy, as recorded in
`jobs.cost_usd` for 8–25 December 2026 (57% storyline updates, 29% entity extraction, 13% mood scoring). The recorded
figures leave out cached prompt tokens. At about one entry every 5 days that is about $2.10 a month for both; daily was
about $11. Running the same entries in batches would save little, because the cost follows the entries, not the cycles.

The gate and the cycle's state live in the server process (`DemoRefreshGate` and `DemoMaintenance`, in the services
dict as `demo_refresh_gate` and `demo_maintenance`; `runserver.py` hands the gate to the auth middleware).

### 3.1 What the restore covers

`SNAPSHOT_TABLES` lists every restored table; `NOT_RESTORED` names the user-scoped tables left alone and why (sessions,
API keys, context files). `tests/test_demo/test_snapshot_coverage.py` fails when a migration adds a table with a
`user_id` (or a foreign-key chain to one) that is in neither list. Of `user_preferences` only the appearance keys are
restored, so an operator's change to `demo_corpus` or `author_pronouns` survives the night.

### 3.2 When a cycle fails

A cycle that cannot finish (jobs still running after `DEMO_JOB_TIMEOUT_S`, an error, a restart) writes no snapshot and
reopens the account. The ledger (`demo_feed_ledger`, migration 0041) is part of the snapshot, so the next cycle
restores the old state and publishes the same days again, once each. A cycle that failed after its restore began
leaves `user-N.cycle` beside the snapshot and is retried every 10 minutes until one completes, including when a retry
is skipped because the account has no `demo_corpus`; at startup the server
also runs every account with such a marker and every account whose snapshot predates the last nightly run. A snapshot
is replaced in one atomic rename, so a crash while saving keeps the last good one. An account with no snapshot yet (a backfill that a restart cut short) starts again as soon
as the server starts; a day stored just before the crash but missing from the ledger is recorded, not stored twice,
and a copy that an ingest failure left without chunks is replaced.
Every merge to `main` restarts production, so a long backfill is expected to resume this way.

## 4. Operating

All server commands run inside the container: `docker exec journal-server uv run journal …`.

| Step | How |
| --- | --- |
| Create the account | Registration is closed in production: switch it on in Admin → Runtime, register the account, switch it off again. Verify the email, then `journal users set-demo --user-id N` (there is no CLI that creates users) |
| Name its diary | `journal demo set-corpus --user-id N {pepys,dorothy}` (before any cycle: without it a cycle is skipped) |
| Author pronouns | `journal users set-pronouns --user-id N {he,she}` |
| Turn the feed on | `DEMO_FEED_ENABLED=true`, restart; accounts without a snapshot start their backfill |
| Pause one account's backfill | Delete its `demo_corpus` row from `user_preferences`, then `docker restart journal-server`. The cycle stops; the account is retried (and skipped) every 10 minutes. `journal demo set-corpus` resumes it at the next unpublished day |
| Run a cycle now | `JOURNAL_API_KEY=<admin key> journal demo run-now --user-id N [--url http://host:8400]`, or `POST /api/admin/demo/run-now`. It resets the account and publishes only what is due |
| Change how often entries appear | `DEMO_FEED_EVERY_DAYS=N`, restart (cost: §3). `1` is daily, with no variation. Days already skipped stay skipped |
| Turn it off | `DEMO_FEED_ENABLED=false`, restart; the accounts stay as they are, without the nightly reset |
| Delete junk "The"/"And" entities | `journal purge-function-word-entities --user-id N --apply`; it rewrites the snapshot so the cleanup survives the next cycle ([entity-tracking](../server/docs/entity-tracking.md#journal-purge-function-word-entities)) |
| Rebuild the entities after an extraction fix | `journal demo rebuild-entities --user-id N` (dry run), then `--apply` (check the Anthropic spend limit first: each entry is one Opus call, and the run on 2026-12-06 hit the monthly limit after about 100): deletes every entity of the account, extracts each entry again oldest first (one model call per entry), points the seed storylines at the new entities and saves a new snapshot. The account stays open while it runs. A restart kills it; `--resume` carries on, and if the nightly cycle runs first it restores the old snapshot, so start again with `--apply` |
| Roll back a bad night | Stop the server, replace `user-N.json.gz` with `user-N.json.gz.prev` in the snapshot directory, start it, run a cycle |

The demo banner and the sign-in page say the account "resets at 3am Amsterdam time", which is the default
`DEMO_MAINTENANCE_HOUR` in production's `Europe/Amsterdam` zone. Change that copy (`DemoBanner.vue`, `LoginView.vue`)
if you change the hour.

Settings (`DEMO_*`): [`server/docs/configuration.md`](../server/docs/configuration.md#optional--demo-accounts).
Snapshots live in `DEMO_SNAPSHOT_DIR`, by default `demo-snapshots/` beside the database.

In production the accounts are users 4 (Pepys) and 5 (Dorothy), with emails on the reserved `.invalid` domain, so no
mail reaches anyone. `DEMO_FEED_ENABLED` lives in the infra repo's compose template, not on the VM:
[`server/docs/production-deployment.md`](../server/docs/production-deployment.md#demo-accounts-migration-0041).

## 5. Signing in

Since 2026-12-02 the journal host is open to the public, with no Cloudflare Access gate in front of it (issue #65).
Registration stays closed, so a stranger can use a demo account or nothing.

- **"Try the demo"** (since 2026-12-04): the sign-in page's "Try the demo" button lists the diaries that
  `GET /api/auth/config` returns, and a click calls `POST /api/auth/demo {"corpus": …}`, which opens the account with
  no password. Rate-limited per IP like login, in the server and in nginx. The `demo_sign_in_enabled` runtime
  setting (Admin → Runtime, seeded from `DEMO_SIGN_IN_ENABLED`) hides the button and closes the route. Details:
  [`server/docs/auth.md`](../server/docs/auth.md#one-click-sign-in-try-the-demo).
- **The password** still works with the ordinary login, and a demo account is never locked out by wrong passwords.
  The passwords are kept off the repo. Opening the account to anyone is acceptable because it holds nothing but
  public-domain text, cannot change anything or call a paid provider except search, and resets every night.

An account can never be both admin and demo (migration 0039's triggers).
