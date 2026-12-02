# Dependency majors: which landed, which waited, and why

Part of tracking issue #81 (run `manual-20261202T200308Z`). The alert fixes, server minor and patch updates, and
Actions majors landed earlier in #83 (`webapp/journal/261202-dependency-backlog-alerts.md`).

## Taken

- **@vueuse/core 15** (#12). `useElementSize` now measures synchronously from the computed padding. happy-dom returns
  that padding as `''`, so the width came back `NaN`, which got past the heatmap's `cw <= 0` "not measured yet" guard
  and gave an invalid date. The guard is now `!(cw > 0)`. Real browsers return `"0px"`, so production never hit it.
- **pinia 4** (#17). No code changes. Its red CI from November did not reproduce on the current tree.
- **anthropic 2.x** (#16, taken at 2.16.0). This moves every call to API version `2026-10-21`, which rejects
  `temperature`, `top_p` and `top_k` on every model, and sends the key as `Authorization: Bearer`. The code uses
  none of the removed features. It sends no sampling parameters to Claude, no documents in assistant turns, no API
  citations, no `MessageParam` constructors, no raw responses, and no custom headers or `httpx` objects.
- **openai 3** (#11). Its only breaking change is the move to `httpx2`. The code passes no HTTP objects in.
- **google-genai 3** (#14), which brought two real changes:
  - It raises `httpx2` transport errors, so `_is_transient` would have stopped retrying Gemini timeouts. It now
    accepts both libraries' classes; a test was written first and failed.
  - Its default API moved from `v1beta` to `v1`. Both Gemini adapters now pin `v1beta`, so production OCR keeps
    running on the API it was verified on. Moving to `v1` needs a live check of structured output first.
- `httpx` and `httpx2` are now declared dependencies, because `src/` imports both and none of the SDKs installs
  `httpx` any more.

## Not taken

- **mcp 2** (#13): the v2 SDK renames FastMCP and rebuilds the server that carries all 112 REST routes. It is a
  migration, tracked in #84. 1.x still gets security fixes.
- **TypeScript 7** (#15): vue-tsc 3.3.14 can't load it, and typescript-eslint supports TypeScript below 6.1 only.

## After the merge (same session)

- Confirmed: `main` CI green for #85. Prod `journal-server` runs aadb415 with anthropic 2.16.0, openai 3.62.2,
  google-genai 3.0.0 and mcp 1.30.0, and started without errors. `journal-webapp` serves the new bundle.
- Confirmed: with the production key, `/v1/models` accepts `Authorization: Bearer` with
  `anthropic-version: 2026-10-21` (200), and rejects a bogus version (400) and a bogus key (401). A real Messages call
  was not possible at the time, so the 2026-10-21 request-body rules rest on the code review only.
- Confirmed: GitHub marked alerts #25 and #28 to #31 fixed about an hour after #83 landed.
- The wrap-up docs audit found four stale version claims: an old "Provider SDK Versions" block in
  `external-services.md`, two `stravalib==2.4` mentions, and the transient-error list in
  `transcription-providers.md`. A follow-up docs PR fixes them.

## What is deliberately not done

- Moving the Gemini adapters from `v1beta` to `v1`: it needs a live check of structured output first.
- The mcp 2 migration (#84) and TypeScript 7 (see "Not taken" above).
