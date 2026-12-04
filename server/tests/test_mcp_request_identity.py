"""An MCP tool call runs as the user who sent it.

The auth middleware sets the requesting user's ID per HTTP request
(``journal.auth._current_user_id``) and MCP tools read it through
``get_current_user_id()``. An MCP session spans many HTTP requests, so
these tests pin that every tool call sees the user of *its own* request —
not the user who opened the session with ``initialize``.

The app is built the way ``mcp_server/runserver.py`` builds it: the SDK's
streamable-HTTP app wrapped in ``build_auth_middleware_stack``, with real
users and API keys, driven through the SDK's session manager.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from journal.auth import (
    McpSessionOwnerMiddleware,
    build_auth_middleware_stack,
    get_current_user_id,
)
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.services.auth import AuthService
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path

_PASSWORD = "correct horse battery"
_MCP_HEADERS: dict[str, str] = {
    "content-type": "application/json",
    "accept": "application/json, text/event-stream",
}


@pytest.fixture
def user_repo(tmp_path: Path) -> Generator[SQLiteUserRepository]:
    factory = ConnectionFactory(tmp_path / "identity.db")
    run_migrations(factory.get())
    yield SQLiteUserRepository(factory)
    factory.close_current()


@pytest.fixture
def auth(user_repo: SQLiteUserRepository) -> AuthService:
    return AuthService(user_repo=user_repo, secret_key="test-secret")


@pytest.fixture
def make_user(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> Callable[[str], tuple[int, str]]:
    def make(email: str) -> tuple[int, str]:
        """Register a verified user; return ``(user_id, api_key)``."""
        user = auth.register_user(email, _PASSWORD, email.split("@")[0])
        user_repo.update_user(user.id, email_verified=True)
        key, _info = auth.create_api_key(user.id, "mcp")
        return user.id, key

    return make


def _build_app(auth: AuthService) -> Any:
    server = MCPServer("identity-test")

    @server.tool()
    def whoami_sync() -> int:
        return get_current_user_id()

    @server.tool()
    async def whoami_async() -> int:
        return get_current_user_id()

    app = server.streamable_http_app(
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["testserver"],
            allowed_origins=["http://testserver"],
        ),
    )
    return build_auth_middleware_stack(app, auth)


def _rpc_body(text: str) -> dict[str, Any]:
    """Parse a JSON-RPC reply sent as JSON or as one SSE ``data:`` event."""
    for line in text.splitlines():
        if line.startswith("data:"):
            return json.loads(line.removeprefix("data:"))
    return json.loads(text)


def _open_session(client: ContractTestClient, key: str) -> str:
    headers = {**_MCP_HEADERS, "authorization": f"Bearer {key}"}
    r = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "identity-test", "version": "0"},
            },
        },
    )
    assert r.status_code == 200, r.text
    session_id = r.headers["mcp-session-id"]
    r = client.post(
        "/mcp",
        headers={**headers, "mcp-session-id": session_id},
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert r.status_code == 202, r.text
    return session_id


def _call(
    client: ContractTestClient, key: str, session_id: str, tool: str, call_id: int
) -> tuple[int, int | None]:
    """Call *tool*; return ``(http_status, user_id the tool saw or None)``."""
    r = client.post(
        "/mcp",
        headers={
            **_MCP_HEADERS,
            "authorization": f"Bearer {key}",
            "mcp-session-id": session_id,
        },
        json={
            "jsonrpc": "2.0",
            "id": call_id,
            "method": "tools/call",
            "params": {"name": tool, "arguments": {}},
        },
    )
    if r.status_code >= 400:
        return r.status_code, None
    result = _rpc_body(r.text).get("result")
    if result is None or result.get("isError"):
        return r.status_code, None
    return r.status_code, int(result["content"][0]["text"])


@pytest.mark.parametrize("tool", ["whoami_sync", "whoami_async"])
def test_tool_call_never_runs_as_the_session_opener(
    auth: AuthService, make_user: Callable[[str], tuple[int, str]], tool: str
) -> None:
    a_id, a_key = make_user("a@example.com")
    b_id, b_key = make_user("b@example.com")

    with ContractTestClient(_build_app(auth)) as client:
        session_id = _open_session(client, a_key)
        assert _call(client, a_key, session_id, tool, 2) == (200, a_id)

        status, seen = _call(client, b_key, session_id, tool, 3)

        # The session still works for the user who opened it.
        assert _call(client, a_key, session_id, tool, 4) == (200, a_id)

    assert seen != a_id, (
        f"call authenticated as B (user {b_id}) ran as A (user {a_id}); HTTP {status}"
    )
    # Rejected exactly as an unknown session is, so B learns nothing.
    assert (status, seen) == (404, None)


@pytest.mark.parametrize("tool", ["whoami_sync", "whoami_async"])
def test_each_call_sees_its_own_user(
    auth: AuthService, make_user: Callable[[str], tuple[int, str]], tool: str
) -> None:
    a_id, a_key = make_user("a@example.com")
    b_id, b_key = make_user("b@example.com")

    with ContractTestClient(_build_app(auth)) as client:
        a_session = _open_session(client, a_key)
        b_session = _open_session(client, b_key)
        assert _call(client, a_key, a_session, tool, 2) == (200, a_id)
        assert _call(client, b_key, b_session, tool, 3) == (200, b_id)
        assert _call(client, a_key, a_session, tool, 4) == (200, a_id)


def test_unknown_session_id_is_not_found(
    auth: AuthService, make_user: Callable[[str], tuple[int, str]]
) -> None:
    _a_id, a_key = make_user("a@example.com")

    with ContractTestClient(_build_app(auth)) as client:
        r = client.post(
            "/mcp",
            headers={
                **_MCP_HEADERS,
                "authorization": f"Bearer {a_key}",
                "mcp-session-id": "not-a-session",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )

    assert r.status_code == 404
    assert r.json()["error"]["message"] == "Session not found"


# -- McpSessionOwnerMiddleware on its own, with a stub MCP app -------------


class _User:
    def __init__(self, user_id: int) -> None:
        self.user_id = user_id


def _stub_mcp_app(new_session_ids: list[str]) -> Any:
    """An ASGI app that opens a session per request without a session ID
    (taking IDs from *new_session_ids* in order) and answers 200 otherwise."""

    async def app(scope: Any, receive: Any, send: Any) -> None:
        headers: list[tuple[bytes, bytes]] = []
        if not any(k == b"mcp-session-id" for k, _ in scope["headers"]):
            headers.append((b"mcp-session-id", new_session_ids.pop(0).encode()))
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": b"{}"})

    return app


async def _request(
    app: Any, user_id: int, method: str = "POST", session_id: str | None = None
) -> tuple[int, str | None]:
    headers = [(b"mcp-session-id", session_id.encode())] if session_id else []
    scope = {
        "type": "http",
        "method": method,
        "path": "/mcp",
        "headers": headers,
        "user": _User(user_id),
    }
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await app(scope, receive, send)
    start = sent[0]
    new_id = dict(start.get("headers", [])).get(b"mcp-session-id")
    return start["status"], new_id.decode() if new_id else None


async def test_guard_records_owner_and_forgets_on_delete() -> None:
    guard = McpSessionOwnerMiddleware(_stub_mcp_app(["s1"]))

    assert await _request(guard, 7) == (200, "s1")
    assert guard.owner_of("s1") == 7
    assert (await _request(guard, 8, session_id="s1"))[0] == 404
    assert (await _request(guard, 7, session_id="s1"))[0] == 200

    assert (await _request(guard, 7, method="DELETE", session_id="s1"))[0] == 200
    assert guard.owner_of("s1") is None
    assert (await _request(guard, 7, session_id="s1"))[0] == 404


async def test_guard_drops_the_oldest_session_past_its_cap() -> None:
    guard = McpSessionOwnerMiddleware(
        _stub_mcp_app(["s1", "s2", "s3"]), max_sessions=2
    )

    for _ in range(3):
        await _request(guard, 7)

    assert guard.owner_of("s1") is None
    assert guard.owner_of("s2") == 7
    assert guard.owner_of("s3") == 7
