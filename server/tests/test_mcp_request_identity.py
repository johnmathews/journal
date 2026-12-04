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
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from journal.auth import build_auth_middleware_stack, get_current_user_id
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
    server = FastMCP(
        "identity-test",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["testserver"],
            allowed_origins=["http://testserver"],
        ),
    )

    @server.tool()
    def whoami_sync() -> int:
        return get_current_user_id()

    @server.tool()
    async def whoami_async() -> int:
        return get_current_user_id()

    return build_auth_middleware_stack(server.streamable_http_app(), auth)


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


@pytest.mark.xfail(strict=True, reason="tool calls must run as the requesting user; see W2")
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

    assert seen != a_id, (
        f"call authenticated as B (user {b_id}) ran as A (user {a_id}); HTTP {status}"
    )
    assert 400 <= status < 500 or seen == b_id, (status, seen)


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
