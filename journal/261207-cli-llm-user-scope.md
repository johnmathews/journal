# CLI commands say who their Anthropic calls are for

> Purpose
>
> Records why `journal` CLI commands run with `--user-id` now send `metadata.user_id`, and what showed it was missing.

## 1. What happened

- The demo entity rebuild (`journal demo rebuild-entities --user-id N --apply`, 2026-12-06 23:58 to 12-07 02:39 CET)
  went through the home server's LLM gateway with no `metadata.user_id`.
- The gateway's dashboard counted its ~$33 (610 calls) as app `journal`, user `none`. That user means "no id sent",
  so the demo spend looked like unattributed spend.
- The cause: the id rides on a contextvar set by the auth middleware and by `run_job`. A CLI command passes through
  neither.

## 2. The fix

- `journal.cli.main` runs every command inside `llm_user_for(args, config)`.
- With `--user-id N`, calls carry N's id, or `demo` for a demo account. Without it they carry nothing, as before.
- If the account can't be read, the calls carry N's raw id. The gateway counts an id it doesn't know as `other`, so
  the fallback never yields `none`, and never yields a label that lets a demo account use John's subscription.
- `tests/test_llm_user.py` covers a demo account, a person, no user and an unreadable database.

## 3. Not covered

- Commands that sweep every user (no `--user-id`) still send no id. None of them runs a demo rebuild; per-user
  scoping inside those loops is a separate change if ever needed.
