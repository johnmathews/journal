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

## 2. What went wrong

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

## 3. Docs

`security-roadmap.md` Tier 2 re-stamped (#3, #4, #5, #6 done; 2b closed because 8400 stays on the LAN for the owner's
MCP clients), `security.md` (ChromaDB on loopback, 8400 on the LAN by design, backups: `journal rechunk` rebuilds the
vectors from SQLite), `production-deployment.md` (the demo feed in production), the compose mirror re-synced.
