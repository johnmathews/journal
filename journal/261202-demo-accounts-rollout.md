# Demo accounts: the rollout

Tracking issue #65, units W7, W18 and W19. Every prod step ran on the owner's go.

## 1. What was done

- **Accounts (00:02 CET).** Registered with a POST to `localhost:8400/api/auth/register` on `media`, so no browser
  was needed: user 4 `pepys@demo.invalid` "Samuel Pepys" and user 5 `dorothy@demo.invalid` "Dorothy Wordsworth".
  The `.invalid` domain (RFC 2606) can never receive mail, so the verification email fails quietly. Emails marked
  verified in SQLite, then `users set-demo`, `demo set-corpus` (pepys, dorothy) and `users set-pronouns` (he, she).
  The shared passwords pass the password policy, which rejects any part of the name or email.
- **Feed and W7 (00:16 CET).** One infra change (home-server PR #509): `DEMO_FEED_ENABLED=true` on `journal-server`
  and ChromaDB on `127.0.0.1:8401`. Applied with `make media t=journal`. Its handler recreates every container on
  `media`, so the stack restarted once. Afterwards `localhost:8401` answers and the LAN address refuses.
- **Backfill.** Started at 00:17 CET with Pepys from 2026-01-01, one entry a minute.
- **Pepys finished at 06:12 CET:** 336 entries and all five seed storylines (the plague year, the
  Navy Office, Elizabeth and the household, money and accounts, the Great Fire). API spend recorded in
  `jobs.cost_usd`: about $34.70.
- **No pushes reached the owner** from either demo account during the backfill (checked 09:08 CET).
- **Dorothy started after Pepys** and reached 236 entries, up to 2026-10-30, before the pause below. Her spend so far
  is $13.89.

## 2. Where it stands: paused

At 10:01 CET Anthropic began refusing calls: the account's spend limit in the Console was reached ("You will regain
access on 2027-01-01 at 00:00 UTC"). On the owner's go at 10:08 CET Dorothy's `demo_corpus` row was deleted, her
unfinished-cycle marker removed (so the old retry loop could not spin; see §3) and `journal-server` restarted.

- Pepys is complete and gains one entry a night once the nightly cycle runs again with a working API key.
- Dorothy stops at 2026-10-30. Her last 7 entries, from 2026-10-24, have no mood scores or entities. The cycle
  re-queues missing extraction and mood jobs before it snapshots, so they are repaired on resume.
- **To resume:** the owner raises the limit, then `docker exec journal-server uv run journal demo set-corpus
  --user-id 5 dorothy` and `docker restart journal-server`. With no snapshot, startup queues her cycle, which carries
  on at the next unpublished day.
- **Not checked yet (W18):** which of Dorothy's seed storylines resolve, and the first nightly cycle after the
  backfill (one new entry per account, visitor changes gone).
- **Changed since:** the plan to let visitors in by Cloudflare Access invitation was withdrawn. How the demo is
  opened to the public is decided after a security review (W20 onward).

## 3. What went wrong

- **Mood scoring was dead.** The first entry logged a 404: `claude-sonnet-4-5` was retired on 2026-11-30. The job
  still reported success, so nothing had flagged it. PR #72 moved the default to `claude-sonnet-4-6` and added a
  test that fails on any retired model ID in the source. It deployed at 00:37 CET, the cycle resumed by itself at
  the next entry, and that entry got mood scores. The 21 entries published before the fix are re-scored by the
  cycle's stale-only mood backfill before it writes the snapshot.
- **The baseline was mislabelled.** Earlier notes said the owner has 115 entries; that was the total. User 1 has 77.
- **zsh on `media`.** A command stored in a shell variable is not word-split, so a loop over `$cmd` ran nothing.
- **Pausing Dorothy's backfill made the retry loop spin (08:20 CET).** At the owner's request Dorothy's
  `demo_corpus` was deleted and `journal-server` restarted. The cycle stopped after 129 entries as intended, but the
  account still had its unfinished-cycle marker. Each retry was skipped ("no demo_corpus") without touching the
  marker, and `request_run` sets the wake event, so the daemon re-queued it on every pass with no wait: about 10,000
  log lines in 30 seconds. No API calls were made. The owner then asked to continue, `demo set-corpus` was run again,
  and the cycle resumed at the next unpublished day (26 May) with nothing lost. Fix: `queue_retries` also waits
  `retry_delay_s` since the account's last retry, with a regression test.

## 4. Docs

`security-roadmap.md` Tier 2 re-stamped (#3, #4, #5, #6 done; 2b closed because 8400 stays on the LAN for the owner's
MCP clients), `security.md` (ChromaDB on loopback, 8400 on the LAN by design, backups: `journal rechunk` rebuilds the
vectors from SQLite), `production-deployment.md` (the demo feed in production), the compose mirror re-synced.

`docs/demo-accounts.md` no longer tells anyone to invite visitors through Cloudflare Access; it says public access is
being decided after a security review. Both parts' READMEs now link `docs/demo-accounts.md`. The demo's read-only mode
(#75) and the per-browser lockout count (#74) shipped after this entry's docs; their doc changes are W26.
