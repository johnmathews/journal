# Every Anthropic call says who it is for

## Why

The home server is getting one LLM gateway on the infra VM that every app's Anthropic calls go through. It counts
usage per app and per person, and learns the person from the Messages API's own `metadata.user_id` (work unit W9 of
the gateway's engineering-team run in the home-server repo). Journal's providers were built once at startup and shared
by every user, so none of them knew whose call they were making.

## What changed

- `src/journal/llm_user.py`: `llm_user_id(user_id, is_demo=)` gives the opaque id (the database id as a string, or
  `demo`), `llm_user_scope()` sets it on a contextvar for a block, and `llm_metadata()` returns
  `{"metadata": {"user_id": ...}}` inside a scope and `{}` outside one.
- All 14 `messages.create` calls (answerer x2, extraction, formatter, intent and query classifiers, mood scorer, OCR,
  reranker, storyline judge x2, narrator and extension decider, heading detector) pass `**llm_metadata()`.
- `RequireAuthMiddleware` opens the scope for every authenticated request, next to the `_current_user_id` contextvar
  MCP tools already read. `asyncio.to_thread` in the REST `handler` copies it into the route bodies.
- `run_job` opens it from the job row: `SQLiteJobRepository.owner(job_id)` returns `(user_id, is_demo)` with one
  join. The OCR dual-pass fan-out already runs its threads under `copy_context()`, so it inherits the id.

## Decisions

- **A contextvar, not a `user_id` parameter on every provider.** Threading the id through 12 provider protocols, their
  services and every test fake would have been a large refactor; `services/usage.py` and the auth middleware already
  use the contextvar pattern for exactly this. Executor threads do not inherit context, so a request's id cannot leak
  into a job, and `run_job` sets the job's own.
- **Demo accounts send `demo`,** on search and on the demo feed's nightly jobs alike, so the gateway can keep demo
  traffic off the subscription.
- **No id where no user is behind the call:** the CLI (`bootstrap-storylines` and the rest) and the maintenance
  threads send no `metadata`. The gateway counts those as `none`.
- Gemini and OpenAI calls are unchanged; the gateway is Anthropic-only.

## Tests

`tests/test_llm_user.py`, written first. Seen red: `ModuleNotFoundError` before the module existed, then, with only
the helpers in place, `KeyError: 'metadata'` on the reranker and both search tests, `{}` from both job tests, and the
guard listing all 14 calls. Green: the helper values, a provider call inside and outside a scope, `GET /api/search`
through the real auth middleware as a user (their id) and as a demo account (`demo`), `run_job` for a user's, a demo
account's and a user-less job, and an AST guard that every `messages.create` under `src/journal` passes
`**llm_metadata()`.
