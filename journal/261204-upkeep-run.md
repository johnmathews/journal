# Upkeep run: eight open issues, one session fix

Engineering-team run `manual-20261204T074000Z`, tracked in #94. The goal was to clear the eight open upkeep issues
(#84, #43, #44, #28, #22, #27, #25, #21) after a check of each against the code. The owner approved the plan at the
gate. Each unit landed as its own PR with CI green, and was checked live where it deploys.

## 1. What landed

| Unit | PR   | Issue | What                                                                     |
|------|------|-------|--------------------------------------------------------------------------|
| —    | #91  | #26   | Archived the three entry-date-integrity docs                             |
| W3   | #95  | #28   | OCI revision and source labels on the webapp image                       |
| W4   | #96  | #22   | Weekly `pip-audit` and `npm audit` (`.github/workflows/audit.yml`)       |
| W5   | #98  | #25   | Rules and `.gitignore` for verification captures                         |
| W6   | —    | #21   | Deleted the stale local seed database (untracked); issue closed          |
| W10  | #99  | #44   | `server/docs/api.md` examples match the contract, with a checker script  |
| W11  | #100 | —     | Each MCP session is tied to the user who opened it                       |
| W7   | #101 | #27   | Dead code and an unused devDependency removed                            |
| W8   | #102 | #43   | Generated contract types replace hand-written duplicates                 |
| W9   | #104 | #43   | The two N+1 entity lookups replaced by joined queries                    |
| W2   | #103 | #84   | MCP Python SDK 1.30.0 → 2.3.0                                            |

W1 was a test, not a PR: it pinned which user an MCP tool call runs as, before the SDK migration. It was red on
1.30.0, so W11 was added to the plan, and its test shipped with W11.

## 2. The finding that changed the plan

On SDK 1.30.0, a request authenticated as one user and carrying another user's `mcp-session-id` ran its tools as the
session's opener (confirmed by W1's test, for sync and async tools). The SDK binds a session to its creator only for its
own OAuth user type, which this server's auth doesn't use. The owner chose a 1.x guard first, merged as a security fix,
then the migration as planned. Exploiting it needed the other user's session ID, which the server sends only to the
user who opened the session. Details: `server/journal/261204-mcp-session-owner.md`.

## 3. Verification on prod (`media`)

- Confirmed: `journal-server` ran `23552db` (#100), then `aca5beb` (#102), `c0fa921` (#104) and `84e4791` (#103),
  read from the image's revision label after each deploy.
- Confirmed after #103: `mcp` 2.3.0 in the container; unauthenticated and bad-key `POST /mcp` return 401; demo login,
  search and dashboard return 200; no tracebacks in the server log.
- Confirmed after #104: a demo entity's mentions all carry their entry dates; its relationships return 200.
- Confirmed read-only: 0 of 6,409 relationship edges link entities of different users, so the joined relationship
  query gives the same tool output as the old per-edge lookups.
- Not checked on prod: a full MCP session (initialize, tools/list) with a real user's key. It was checked on a local
  server built from #100 and from #103, and in the #103 container image.

## 4. Wrap-up

A docs audit against the shipped code found stale claims, now fixed in this wrap-up:
- `server/README.md` still named FastMCP;
- the `server/CLAUDE.md` test counts (~2950, 2594) were far off the current ~4000;
- `server/CLAUDE.md` linked the old CI workflow name;
- `auth.py`'s module docstring didn't mention the session guard;
- the `EntityMention.entry_date` docstring described a race that #104 removed.

It also added pointers to `scripts/check_api_doc_examples.py` and to the session guard in `architecture.md`.

The security scan of the run's diffs found no keys, tokens or demo passwords. The only addresses are `example.com`
test fixtures.

## 5. What is deliberately not done

- Tightening `EntityMention.entry_date` to non-null is a contract change, so it is filed as #105 rather than slipped
  into the wrap-up.
- The REST routes don't check the `Host` header; only `/mcp` does. This matches 1.30.0, where the check also lived only
  in the streamable-HTTP transport (`mcp/server/streamable_http.py:450`). Not a regression, and not filed.
- The session guard's table keeps entries for sessions the 2.x SDK closes after 30 idle minutes, until its 10,000 cap
  drops them. Harmless, so it is left alone.
- `server/.engineering-team/deployment-readiness-report.md` still names FastMCP. It is a historical report, not a
  living doc.
