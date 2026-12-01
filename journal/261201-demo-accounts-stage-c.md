# Demo accounts, stage C: per-account context files and the narrator's author

> Purpose: the third of six PRs towards two shared demo accounts (Samuel Pepys, Dorothy
> Wordsworth). This one makes the two things that described the owner (the OCR glossary and the
> narrator's "he"/"John") belong to each account instead.

## 1. Brief

Stage B (#68) made a shared login safe. Stage C does W8 (context files per account, F1, F24's
context half) and W11 (the narrator names the author by the account's name and pronouns, F10).
Tracking issue #65; run `manual-20261130T223505Z`.

## 2. What changed

- **Context files per account.** Table `user_context_files` (migration 0040): 32 KB a file,
  100 KB and 50 files an account, names of 1–48 plain characters. OCR and transcription get the
  uploader's files on every call (`extract(..., context=)`, `transcribe(..., context=)`); providers
  no longer read `OCR_CONTEXT_DIR`. The composed text is the same blob the directory loader built
  (name order, `# <name>` headings), so an imported account's prompt is unchanged.
- **API:** `GET/PUT/DELETE /api/users/me/context-files[/{name}]`. A demo account may read its
  files, not change them.
- **CLI:** `journal context import --user-id N [--dir D]` (default `OCR_CONTEXT_DIR`) and
  `journal users set-pronouns --user-id N {she,he,they}`.
- **Removed:** the OCR and transcription context reload endpoints and their Admin → Server buttons.
  Nothing is left to reload.
- **Narrator.** The prompt takes the account's display name and `author_pronouns` preference
  (default `they`). PATCH preferences refuses any other value before writing.
- **Startup warning** while `OCR_CONTEXT_DIR` holds files and no account has any.
- **Docs:** context-files, ocr-context, configuration, api, auth, security,
  transcription-providers, production-deployment (an "after deploying migration 0040" step),
  storylines, roadmap notes, `server/CLAUDE.md`, `.env.example`, `context/README.md`.

## 3. Found on the way

- **Confirmed (code read, then a test):** the `transcription_context_enabled` runtime setting had
  no effect after startup. The context was baked into the provider at construction and nothing
  rebuilt it when the setting changed. Reading context per call fixes it;
  `test_user_context_wiring.py` switches it at runtime.
- **Confirmed by red tests**, from the code review: a lone surrogate in a PUT body was a 500; an
  account could create unlimited empty files; a non-UTF-8 file crashed the import with a traceback.
- On prod the CLI runs as `docker exec journal-server uv run journal …`; the bare `journal` script
  is not on the container's PATH (`fitness-operations.md`).

## 4. Decisions

- **Read per call, no cache.** A SQLite read of at most 100 KB next to a model call of seconds; an
  edit reaches the next upload and there is no cache to go stale. The plan said "cached by
  `(user_id, max(updated_at))`"; a delete of an older file would not change that key.
- **No `position` column.** Files are ordered by name, as the directory loader did, so the owner's
  prompt stays byte-identical after the import.
- **Routes under `/api/users/me/`** beside preferences, not the plan's `/api/me/`.
- **Demo accounts cannot change context files** (a deny rule): every visitor shares them, and the
  demo seeds (W17) set them.
- **The retrying transcription fallback still gets no context**, as before; dual-pass OCR and
  shadow transcription give it to both sides.

## 5. What is deliberately not done

- **No webapp UI** for context files or pronouns: that is W13 in Stage D.
- **The import is not one transaction.** Every file is checked first; a write failing partway
  leaves a partial import that a rerun completes. Documented, not changed.
- **No prompt-cache work for small glossaries.** Below about 4,096 tokens Anthropic ignores
  `cache_control`; the provider warns once per distinct glossary.

## 6. Verification

- Each unit was red first: narrator prompt tests (3 of 4 failing on `'John' is contained here`),
  the engine author test (behavioural, after an unused parameter), the author resolver and
  preference tests (9 failing), wiring tests (`_author_for` None), repository (22 of 23), API
  (14, routes 404), acceptance through `IngestionService` (6 failing: user 2's glossary absent),
  import CLI (7), and the four review fixes plus the startup warning.
- Server: 3730 passed, coverage 91% (`uv run pytest -m "not integration" --cov`). Webapp: 2135
  passed, branches 86.08% (`npm run test:coverage`).
- Nothing here was observed in production. After deploy, until
  `journal context import --user-id 1` runs, the owner's OCR has no glossary.
