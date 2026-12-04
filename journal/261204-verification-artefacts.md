# Verification captures stay out of the repo

Issue #25: screenshots, Playwright output and review diffs from UI checks landed inside the checkout, where
`.gitignore` hid them. The 2026-09-07 tidy removed about 31 MB of them, and nothing stopped it from happening again.

- The producers are agent sessions, and they read `CLAUDE.md`. So the fix is a rule there: a new "Verification
  artefacts" section says captures go to the session's scratchpad or `/tmp`, and a session deletes what it made.
- Root `.gitignore` now ignores `.playwright-mcp/`, which only the part `.gitignore` files covered. A session that
  runs Playwright MCP from the repo root no longer leaves untracked output.
- `webapp/docs/development.md` gained a "Verification artefacts" section, with a listing command and an `rm -rf`
  of named capture and build folders.
- Rejected: `git clean -X` with pathspecs. In a dry run in the main checkout it listed `.engineering-team/`,
  `node_modules/`, `.venv/` and the agent-state folders, despite the pathspecs. The docs warn against it.
- Not done: no retention policy and no `npm run clean` script. Keeping captures out of the repo removes the need for
  either.
