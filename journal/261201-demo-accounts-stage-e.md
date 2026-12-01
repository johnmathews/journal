# Demo accounts, stage E: the nightly reset and the diary feed

> Purpose: the fifth of six PRs towards two shared demo accounts (Samuel Pepys, Dorothy
> Wordsworth). This one makes a demo account fill itself from its diary and forget its visitors
> every night.

## 1. Brief

Stages A–D made the instance safe for shared logins and gave each account its own glossary and
pronouns. Stage E builds the demo itself: W16, the nightly maintenance service (plan decision D3),
and W17, the seeds (glossaries, storylines), with W15's corpora and date mapping folded in from
`dabd749`. Tracking issue #65; run `manual-20261130T223505Z`. Design doc: `docs/demo-accounts.md`.

## 2. What changed

- **The 503 window.** `services/demo/gate.py`: a per-user switch the auth middleware checks after
  the demo lock. A closed account gets 503 `demo_refreshing` with `Retry-After: 60` on everything
  but `GET /api/auth/me` and `POST /api/auth/logout`, the contract the webapp's refreshing page
  (stage D) already used. The gate counts each demo account's requests in flight, under the same
  lock as the close, so the cycle can wait for a request that slipped in first.
- **Snapshot and restore.** `services/demo/snapshot.py`: 32 tables restored by scope condition,
  parent-first, ids kept, in one `BEGIN IMMEDIATE` transaction; ChromaDB chunks exported by
  `user_id` metadata (paged, float32, base64) and put back. Only the appearance keys of
  `user_preferences` are restored, so an operator's `demo_corpus` or pronoun change survives.
  Gzipped JSON per user, `.prev` kept.
- **The feed.** `services/demo/feed.py` with migration 0041 (`demo_feed_ledger`, part of the
  snapshot). Publishing goes through `ingest_text` and `queue_text_followups`, a function factored
  out of the text and file ingest routes so the demo gets the same jobs as the webapp.
- **The cycle.** `services/demo/maintenance.py`: close, drain, wait for jobs, restore, sync the
  glossary, publish due days (throttled, waiting for each entry's jobs), re-queue lost follow-ups,
  create missing seed storylines, snapshot, reopen. One daemon thread; nightly at
  `DEMO_MAINTENANCE_HOUR`, on request, and at startup for accounts that need it.
- **Seeds.** `journal/demo/seeds/{pepys,dorothy}/` (three context files and five storylines each,
  written by a subagent and checked against the corpus) and `services/demo/seeds.py`.
- **Operating.** `POST /api/admin/demo/run-now` (contract `DemoRunNowResponse`),
  `journal demo set-corpus`, `journal demo run-now` (calls the route with `JOURNAL_API_KEY`),
  and `DEMO_FEED_ENABLED` (off), `DEMO_MAINTENANCE_HOUR`, `DEMO_SNAPSHOT_DIR`,
  `DEMO_JOB_TIMEOUT_S`, `DEMO_PUBLISH_INTERVAL_S`, `DEMO_FEED_START`.

## 3. Found on the way

- **A crash between storing an entry and its ledger row** would publish the day twice during the
  first backfill, which has no snapshot to roll back to. The publisher now adopts an identical
  stored entry. Confirmed by a test seen red (`[1, 2] == [1]`).
- **A restart cancels queued follow-ups**, and every merge to `main` restarts prod while a
  backfill of several hours runs. Each cycle now re-queues extraction and mood scoring for entries
  that lack them. Confirmed by a test seen red.
- **The local run found a half-stored entry.** The local `.env` holds a placeholder OpenAI key, so
  the first local publish stored the entry row and then failed to embed it (`chunk_count 0`). The
  adopt rule above would have recorded that broken entry as published. Fixed: a copy without
  chunks is deleted and the day stored again. Test seen red (`assert (1 != 1)`).
- **Code review (fresh subagent) found three robustness gaps**, all fixed with tests seen red by
  hand-made breaks:
  1. a cycle failing after the restore began (ChromaDB between delete and import) reopened a
     half-restored account until the next night. Now a `user-N.cycle` marker makes it retry every
     10 minutes;
  2. a restart mid-cycle was never resumed, and a server down at 03:00 skipped the night. Startup
     now runs accounts with a marker or with a snapshot older than the last nightly run;
  3. saving renamed the current snapshot away before the new one was in place. Now the old file is
     copied to `.prev` and the new one replaces it in one rename, after an fsync.
  The review's fourth point (a streaming request could stall the drain every night) does not apply:
  no route streams. Its fifth, the search cache, is fixed: it is now cleared whenever a cycle
  changed data, not only after a restore.
- **Docs audit (fresh subagent)** corrected the backfill counts (about 335 and 265 entries as of
  today, not 330 and 220) and "every route" (a demo-locked route still answers 403 during the
  window), completed the run-now error list, and added the deploy-runbook note.

## 4. Decisions

- **The route lives in `api/admin_demo.py`, not `auth_api/admin.py`**, which promises to stay
  under 250 lines. It sits under `/api/admin`, so the demo deny rule already covers it.
- **The CLI calls the running server** with an admin API key instead of running a cycle itself, as
  the plan required: one process keeps storyline work single-writer.
- **Context files are not restored but synced** from the seeds every cycle: visitors cannot write
  them, and a deploy that changes a seed reaches the account the next night.
- **Seed storylines are created when missing, by name**, not marked done in a preference: a
  preference survives a restore, so a crash after creating a storyline but before the snapshot
  would have marked it done and never created it again.
- **`DEMO_FEED_START` was added** (not in the plan) so a local or staged run can publish a few
  days instead of a backfill of hundreds through the paid APIs.

## 5. What is deliberately not done

- **No local end-to-end run.** The owner skipped it: there is no real OpenAI key locally. The
  first real cycle runs on prod in W18, after merge and with the owner's go.
- **The seeds' storyline anchors are unverified.** They are guesses at the names extraction will
  produce; a storyline whose anchors match nothing is retried nightly. W18 checks which ones
  appeared.
- **No per-user job quotas** (#60) and no plan for after Pepys's last entry in 2030 (#62).
- **W7 (ChromaDB on loopback) and turning the feed on** ship with W18 through the infra repo.

## 6. Verification

- Confirmed: `uv run pytest -m "not integration"`: 3899 passed; coverage 91% overall. The new
  modules are 82–100%. `tests/integration` against the dev ChromaDB on 8401: 13 passed.
- Confirmed: `ruff`, the webapp's ESLint and Prettier check, and `contract:check` are clean.
- Confirmed: the coverage guard fails when a user-scoped table is removed from the restore list
  (`jobs` removed by hand: "ignores: ['jobs']").
- Confirmed: the wheel built from `server/` contains `journal/demo/data/*` and
  `journal/demo/seeds/**`.
- Not verified: any cycle against real providers. The only local attempt stopped at the first
  embedding (placeholder key).
