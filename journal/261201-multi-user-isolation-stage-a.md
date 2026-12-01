# Multi-user isolation, stage A

> Purpose: the first of six PRs that make the instance safe for two shared demo accounts (Samuel
> Pepys, Dorothy Wordsworth) and self-registered users. This one closes the places where one user's
> data, credentials or work could reach another.

## 1. Brief

Owner, 2026-11-30: show the app to people without sharing personal data, through demo accounts fed
daily from real diaries, on the same instance, behind Cloudflare Access, with shareable logins. The
run (engineering-team `manual-20261130T223505Z`) evaluated multi-user readiness first. Its report
found the data layer already per-user, but configuration and side channels still assumed one
owner. Stage A fixes the side channels; later stages add a demo-account lock, per-user context
files, the diary feed and the nightly reset.

## 2. What changed

- **No silent owner fallback.** Every write path (ingestion, re-embed, rechunk,
  `update_entry_text`, entity resolution, `create_entity`) requires `user_id`. A missing user raises
  `MissingUserError` (`services/ingestion/ownership.py`) before any paid provider call; the image,
  audio and reprocess workers fail the job instead of writing to user 1. `journal ingest` and
  `ingest-multi` require `--user-id`.
- **Cross-user leaks closed.** Mood-score pruning is per user; the upload duplicate check looks only
  at the uploader's entries; the Slack bot token is sent only for admins' URL ingests;
  `/api/settings` hides runtime settings and the author name from non-admins, and
  `/api/settings/runtime` is admin-only; `/api/health` gives non-admins their own ingestion stats
  only and empty server-wide blocks. Admins keep server-wide numbers on the admin overview.
- **Pushover.** The server's default keys (the owner's) apply to admins only. Two new success topics
  govern the entity-extraction and mood-scoring pushes; both default on, so existing pushes continue.
  A test notification with no keys says "Add your Pushover keys to send a test notification."

## 3. Found on the way (confirmed by red tests)

- The MCP tool `journal_update_entry_text` crashed on every call: it passed `user_id=` to a method
  that took none. Fixed by the signature change.
- `journal rechunk` and `update_entry_text` re-tagged other users' vectors as user 1's, so user 2's
  text would have surfaced in user 1's semantic search. Fixed.
- `/api/health` summed `total_chunks` over every user. Fixed.

## 4. Decisions

- The two new notification topics default **on**: the implementer chose off, which would have
  silently stopped pushes the owner gets today.
- Admins see server-wide ingestion stats; everyone else sees their own.
- Scope changed at the mockup pick: mood facets and name casing stay universal by design, so the
  planned per-user versions were dropped. Only context files and author pronouns become per user.

## 5. What is deliberately not done

- `create_entry` in the repository still defaults to user 1, `JobRunner.submit_*` still accepts no
  user, and the Slack token goes to any admin rather than the owner: none is reachable from a shipped
  path. Filed as #63.
- Per-user job fairness (#60), job-cost accuracy and BM25 statistics (#61), and the Pepys wrap policy
  (#62) are out of scope for the run.
- The server docs touched here were already out of line with Prettier's settings on `main`; they
  were not reformatted.

## 6. Verification

- Server: 3568 passed, 11 integration deselected; ruff clean. Webapp: contract check, lint, format,
  2140 tests with coverage (92.6 / 86.1 / 91.7 / 94.9) and build all pass.
- Independent docs audit and code review ran before commit; four doc fixes and the admin-tiles fix
  came out of them.
