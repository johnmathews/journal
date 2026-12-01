# Mood scorer: the retired Sonnet 4.5

## What happened

Anthropic retired `claude-sonnet-4-5` on 2026-11-30. Mood scoring defaulted to it, so from that day every
call returned a 404 and the scorer logged a warning per entry and carried on. Nobody noticed: the owner's
last entry predates the retirement. It surfaced at 00:17 CET on 2026-12-02, in the first entry the Pepys
demo backfill published (entry 135), during the W18 rollout (#65).

## What changed

- `MOOD_SCORER_MODEL` defaults to `claude-sonnet-4-6` (config and the provider's own default). Same price,
  and `claude-sonnet-4-6` was already the answerer's model. Forced `tool_choice`, which the scorer uses, works
  on it: checked against the live API from the prod container.
- `tests/test_retired_models.py` fails while any retired model ID appears in `src/journal`. Add a model to its
  list when its retirement is announced. The other Anthropic models in use (`claude-haiku-4-5`,
  `claude-sonnet-4-6`, `claude-opus-4-6`, `claude-opus-4-7`) answered a one-token probe on 2026-12-02.
- Docs that named the model: `configuration.md`, `architecture.md`, `mood-scoring.md`, `external-services.md`,
  `CLAUDE.md`.

## Repair

Entries published while the model was dead have no mood scores. For the demo accounts the next maintenance
cycle re-queues a stale-only mood backfill before it writes the snapshot, so the gap closes by itself once
this deploys. No other account has an entry since 2026-11-30.
