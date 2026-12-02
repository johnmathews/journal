# Context Files

Context files are short markdown lists of the proper nouns, places, recurring topics, and
domain-specific terms that show up in your handwritten and dictated journal entries. Each account
has its own. They prime two pipelines:

1. **OCR** — injected as part of the system prompt so the vision model prefers known spellings
   when the handwriting is ambiguous. See [`ocr-context.md`](ocr-context.md) for the full
   mechanism, cache strategy, and failure modes.
2. **Voice transcription** — stripped of markdown, truncated to ~200 tokens, and passed to
   OpenAI Whisper as the `prompt` parameter so it biases toward the same spellings. Gemini gets
   the full text as a system instruction.

A single set of files drives both pipelines.

## Where they live

In the database, in the `user_context_files` table (migration 0040), one row per file per
account. You manage them through the API (see [Editing](#editing)). Nothing is read from disk at
runtime.

The files are read on **every** OCR and transcription call, from the account that uploaded. An
edit applies to that account's next upload, with no restart and no reload. Another account's
uploads never see your files.

`OCR_CONTEXT_DIR` is no longer read by the providers. It is only the default `--dir` for
`journal context import` (see [Moving from OCR_CONTEXT_DIR](#moving-from-ocr_context_dir)).

## File format

A file has a name and markdown content.

**Name.** 1 to 48 characters: letters, digits, spaces, `_` and `-`. It starts with a letter or
digit and has no spaces at either end (`[A-Za-z0-9][A-Za-z0-9 _-]{0,47}`).

**Caps**: 32 KB per file and 100 KB per account, counted in UTF-8 bytes, and 50 files per
account. A write that would break any of them is refused whole.

**Composition.** The files are sorted by name. Each goes under a `# <name>` heading, with `_`
and `-` in the name turned into spaces. Empty files are skipped. The result is one blob, the
same for OCR and transcription. It is built from the uploader's files at the start of each call.

Plain markdown. Bullet points with bold names work best. Names become headings in the OCR system
prompt, so pick descriptive ones. Examples of file content:

```markdown
- **Adi** — close friend (sometimes mis-spelled "Addy" or "Eddie")
- **Dr. Patel** — physiotherapist
- **Ritsya** — daughter (also "Ritzya")
```

```markdown
- **Hampstead Heath** — park I run on
- **Blue Bottle** — café in North London
- **Old Street** — London Underground station
```

```markdown
- **journal** — this monorepo: Python backend in `server/`, Vue webapp in `webapp/`
- **Mosaic** — the admin UI template the webapp is derived from
- **dual-pass OCR** — Anthropic + Gemini reconciliation
```

```markdown
- **PRAGMA user_version** — SQLite migration version mechanism
- **HRV** — heart-rate variability
- **microcycle** — a 7-10 day training block
```

Saved as `people`, `places`, `topics` and `glossary`, these compose to `# glossary`,
`# people`, `# places` and `# topics` sections, in that order.

## Does this help voice transcription?

Yes — for proper nouns in particular. Whisper's `prompt` parameter is documented to bias the
model toward correct spellings of the words it contains. So names like `Adi` or `Ritsya` that
Whisper would otherwise spell phonetically should now come back correctly.

The `prompt` is **not** a system instruction; it's a piece of preceding text that Whisper
treats as if it were the speaker's previous utterance. That's why dense lists of names work
better than long-form prose — there's no time spent "understanding" the prompt, only spelling
priors.

### What works best for transcription

- **Proper nouns** — names, places, brands, neighbourhoods.
- **Unusual words** — domain jargon, technical terms, foreign words.
- **Spellings of homophones** — e.g. "Hampstead" vs "Hampsted".

### What doesn't help

- Long-form descriptions of relationships ("Adi is my best friend from Berlin").
- Paragraphs of context — the 200-token cap is tight; anything beyond proper nouns and key
  terms gets truncated.

The builder strips markdown structure (headings, bullets, bold) before sending to Whisper, so
you can keep your files human-readable without paying for the syntax in token budget.

## Token budget

| Pipeline                       | Cap                   | Notes                                                            |
|--------------------------------|-----------------------|------------------------------------------------------------------|
| OCR (Anthropic)                | ~no practical limit   | Cached per session via `cache_control`. See ocr-context.         |
| OCR (Gemini)                   | ~no practical limit   | No caching, but generally fast.                                  |
| Transcription (OpenAI)         | **200 tokens**        | Hard truncation at a token boundary. Whisper-style spelling bias.|
| Transcription (Gemini)         | ~no practical limit   | Full glossary becomes the system instruction (not a `prompt`).   |

The 200-token cap **only applies to the OpenAI transcription adapters** (`gpt-4o-transcribe`,
`gpt-4o-mini-transcribe`, `whisper-1`), because the OpenAI `/audio/transcriptions` endpoint
exposes spelling bias only via the `prompt` parameter — which has a documented hard cap. If
the composed context exceeds 200 tokens, the OpenAI prompt truncates first and the remaining
content (deeper into the name-sorted files) is silently dropped from the OpenAI voice
pipeline only.

The Gemini transcription adapter is different: it accepts a `system_instruction` and the full
markdown glossary is wired into it verbatim, so it sees the entire context regardless of size.
This is one of the reasons to prefer Gemini when the glossary is large enough that OpenAI
truncation is biting (see `docs/transcription-providers.md`). The OCR pipeline always sees the
full set.

If you're hitting the cap, reorder by importance — name files like `01-people`,
`02-places` to control which entries survive the truncation.

## Editing

Use the account's own routes (full contract in [`api.md`](api.md#context-files)):

```bash
# list files and the caps
curl -b "session_id=$SESSION" http://localhost:8400/api/users/me/context-files

# create or replace one file
curl -X PUT -b "session_id=$SESSION" -H 'Content-Type: application/json' \
  -d '{"content": "- **Adi** — close friend"}' \
  http://localhost:8400/api/users/me/context-files/people

# delete one file
curl -X DELETE -b "session_id=$SESSION" http://localhost:8400/api/users/me/context-files/people
```

An edit applies to the account's next upload. There is nothing to reload. In the webapp the files are edited in
Settings → Context files ([`webapp/docs/architecture.md`](../../webapp/docs/architecture.md)).

**Demo accounts** may read their files (`GET`) but not change them: `PUT` and `DELETE` return
`403 demo_locked`.

## Moving from OCR_CONTEXT_DIR

Before migration 0040 the server read one directory, `OCR_CONTEXT_DIR`, for everyone. To copy it
into an account once:

```bash
journal context import --user-id 1 [--dir ./context]
```

- Every `*.md` file except `README.md` is imported. The file stem becomes the name.
- A file of the same name already in the account is replaced.
- Every file is checked (UTF-8, name rules and the caps) before any is written, so a refused file
  leaves the account unchanged. The writes are one per file; if one fails partway, run the
  import again.
- The directory is only read, never changed.
- `--dir` defaults to `OCR_CONTEXT_DIR`.

An account imported this way sends the same prompt the old directory loader built.

Until the import runs, nothing reads the directory, so OCR and transcription run without a
glossary. The server logs a warning at startup while `OCR_CONTEXT_DIR` holds `*.md` files and no
account has any context files.

## Toggling the feature

- **No files, no priming.** An account with no context files (or only empty ones) gets the bare
  OCR prompt and no transcription context.
- `TRANSCRIPTION_CONTEXT_ENABLED` (default `true`; runtime setting `transcription_context_enabled`)
  — set to `false` for OCR priming but no transcription priming. It is read on every
  transcription call, so a change in the admin settings applies to the next voice note.

## Which provider gets the context

- **Retrying transcription:** the primary gets the context; the fallback never does.
- **Shadow transcription:** both providers get it.
- **Dual-pass OCR:** both passes get it.

## Hallucination warning

Both pipelines include explicit anti-hallucination instructions. The OCR system prompt tells
Claude to only prefer a glossary spelling when the handwritten token is **visually consistent**
with it. The Whisper prompt does not have a system-instruction equivalent, so it's a softer
bias — but Whisper already has a strong language-model prior, and proper-noun context only
nudges it.

Spot-check the first ~20 entries after enabling either feature to confirm you're getting
accuracy gains, not plausible-sounding fabrications. If a name keeps getting auto-corrected
**toward** an entry that wasn't actually said/written, remove it from the file.

## Related docs

- [`ocr-context.md`](ocr-context.md) — full mechanism, cache strategy, and risk analysis for OCR.
- [`api.md`](api.md#context-files) — the context-file routes and their errors.
- [`transcription-providers.md`](transcription-providers.md) — how each transcription provider uses the context.
- `context/README.md` — what the `context/` directory is for (a one-off import).
