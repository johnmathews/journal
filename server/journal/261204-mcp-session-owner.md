# MCP sessions belong to the user who opened them

Found while sizing the MCP SDK 2.x migration (#84), and confirmed by a test on 2026-12-04.

## 1. What was wrong

An MCP session (`mcp-session-id`) spans many HTTP requests. On SDK 1.30.0, tool calls inside a session ran with
the user ID of the request that opened it, not the request that made the call. A request authenticated as one user
but carrying another user's session ID ran its tools as that other user. It needed the other user's session ID,
which the server sends only to the user who opened the session.

The SDK binds a session to its creator only when `scope["user"]` is its own OAuth `AuthenticatedUser`
(`streamable_http_manager.py`, `_session_owners`). This server's `SessionOrKeyBackend` sets its own user class, so
the SDK saw every request as the same anonymous credential and never refused one.

## 2. The fix

`McpSessionOwnerMiddleware` in `auth.py`, installed by `build_auth_middleware_stack` inside
`RequireAuthMiddleware`, so the user is already known:

- a request to `/mcp` without a session ID may open one, and the new ID from the response is recorded against the
  user;
- a request with a session ID passes only for its owner. Anyone else gets the SDK's own 404 body, so a session
  owned by someone else looks the same as no session at all;
- a successful `DELETE` forgets the session, and the table drops its oldest entry past 10,000.

The guard lives in our layer rather than in the SDK's auth types, so it doesn't depend on the SDK version and
carries over to the 2.x migration unchanged.

## 3. Verification

- `tests/test_mcp_request_identity.py` drives the real stack (the SDK's streamable-HTTP app inside
  `build_auth_middleware_stack`, real users and API keys). It was red on `main`: `call authenticated as B (user 3)
  ran as A (user 2); HTTP 200`, for a sync and an async tool. With the guard, B gets 404 and A's session keeps
  working.
- Unwiring the guard from the stack by hand turns the same test red again.
- Unit tests with a stub app cover owner recording, `DELETE`, unknown sessions and the size cap.
