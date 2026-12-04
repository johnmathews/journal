# Provider failures fail the job (#88)

## What happened

On 2026-12-03, while Anthropic was refusing calls, a Pepys entry got no mood scores and no entities, and both
jobs ended `succeeded`. `MoodScoringService.score_entry` caught every scorer exception and returned 0, and the
`mood_score_entry` worker marked that a success with `scores_written: 0`. The stale-only `entity_extraction`
batch caught the per-entry error into `warnings` and also succeeded. The demo cycle re-queues that work each
night; any other account would have kept the gap with no notification.

## What changed

- `MoodScoringService.score_entry_or_raise` raises the scorer's own exception, or `MoodScoringError` when the
  call returns no scores. It returns 0 only when there is nothing to score. `score_entry` wraps it and still
  never raises, so inline ingestion is unchanged.
- The `mood_score_entry` worker and `backfill_mood_scores` use the raising variant. A failed call now ends the
  job `failed` (notified, pipeline summary included) or lands in the backfill's `errors` instead of `skipped`.
- `ExtractionResult.error` marks an entry whose extraction raised inside `extract_batch`. The
  `entity_extraction` job reports `entries_failed`.
- A batch where every entry failed is marked `failed`, with the first error in the message. A partial failure
  still succeeds, and the success push adds "Failed N entries". This is the rule for both `mood_backfill` and
  batch `entity_extraction`: one bad entry in fifty is not a failed run, but an outage is.
- `PushoverNotificationService` sends no job pushes for a demo account and leaves its failures out of the
  admin fan-out. Before this, the only thing keeping demo failures off the owner's phone was that they never
  failed.

## Decisions

- No automatic retry for these jobs. `run_with_retry` backs off for up to 48 minutes, which would hold a Pool A
  worker and could push the demo cycle past `DEMO_JOB_TIMEOUT_S`. The failed state is enough: the entry still has
  no mood scores or a stale extraction flag, so the next stale-only run or the demo cycle picks it up.
- The scorer's own exception is re-raised rather than wrapped, so `friendly_error` and `is_transient` classify
  it as before.

## Tests

Failing first, then passing: `TestProviderFailureFailsJob` in `tests/test_services/test_jobs_runner.py` (the
real `MoodScoringService` with a raising scorer), `TestScoreEntryOrRaise` in `test_mood_scoring.py`, the
backfill error count, `ExtractionResult.error` in `test_entity_extraction.py`, and
`TestDemoAccountsSendNoJobPushes` in `test_notifications.py`.
