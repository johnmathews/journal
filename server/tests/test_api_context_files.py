"""``/api/users/me/context-files``: each account's own context files (W8)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from journal.auth import AuthenticatedUser, _current_user_id
from journal.db.context_file_repository import (
    MAX_ACCOUNT_BYTES,
    MAX_FILE_BYTES,
    SQLiteContextFileRepository,
)
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.demo_policy import is_demo_denied
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path

    from starlette.testclient import TestClient

URL = "/api/users/me/context-files"


class _AsUser:
    """ASGI shim that signs every request in as one user."""

    def __init__(self, app, user_id: int) -> None:  # noqa: ANN001
        self.app = app
        self.user_id = user_id

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope["type"] in ("http", "websocket"):
            scope["user"] = AuthenticatedUser(
                user_id=self.user_id, email=f"u{self.user_id}@example.com",
                display_name=f"User {self.user_id}", is_admin=False,
                is_active=True, email_verified=True,
            )
            token = _current_user_id.set(self.user_id)
            try:
                await self.app(scope, receive, send)
            finally:
                _current_user_id.reset(token)
        else:
            await self.app(scope, receive, send)


@pytest.fixture
def api_factory(tmp_path: Path) -> ConnectionFactory:
    f = ConnectionFactory(tmp_path / "context_files_api.db")
    run_migrations(f.get())
    return f


@pytest.fixture
def user_ids(api_factory: ConnectionFactory) -> tuple[int, int]:
    users = SQLiteUserRepository(api_factory)
    return (
        users.create_user("one@example.com", "One").id,
        users.create_user("two@example.com", "Two").id,
    )


@pytest.fixture
def client_for(
    api_factory: ConnectionFactory,
) -> Generator[Callable[[int], TestClient]]:
    from mcp.server.mcpserver import MCPServer

    from journal.api import register_api_routes

    services = {
        "user_repo": SQLiteUserRepository(api_factory),
        "context_file_repo": SQLiteContextFileRepository(api_factory),
    }
    clients: list[ContractTestClient] = []

    def make(user_id: int) -> TestClient:
        # One app per client: a MCPServer session manager runs only once.
        app = MCPServer("test-context-files")
        register_api_routes(app, lambda: services)
        tc = ContractTestClient(
            _AsUser(app.streamable_http_app(), user_id), raise_server_exceptions=False,
        )
        tc.__enter__()
        clients.append(tc)
        return tc

    yield make
    for tc in clients:
        tc.__exit__(None, None, None)


@pytest.fixture
def one(client_for: Callable[[int], TestClient], user_ids: tuple[int, int]) -> TestClient:
    return client_for(user_ids[0])


@pytest.fixture
def two(client_for: Callable[[int], TestClient], user_ids: tuple[int, int]) -> TestClient:
    return client_for(user_ids[1])


def test_a_new_account_has_no_files_and_learns_the_limits(one: TestClient) -> None:
    resp = one.get(URL)
    assert resp.status_code == 200
    assert resp.json() == {
        "files": [],
        "max_file_bytes": MAX_FILE_BYTES,
        "max_account_bytes": MAX_ACCOUNT_BYTES,
    }


def test_put_saves_a_file_and_get_lists_it(one: TestClient) -> None:
    resp = one.put(f"{URL}/people", json={"content": "Ada Lovelace — née Byron"})
    assert resp.status_code == 200
    saved = resp.json()
    assert saved["name"] == "people"
    assert saved["content"] == "Ada Lovelace — née Byron"
    assert saved["size_bytes"] == len("Ada Lovelace — née Byron".encode())
    listed = one.get(URL).json()["files"]
    assert [f["name"] for f in listed] == ["people"]
    assert listed[0] == saved


def test_a_name_with_a_space_round_trips(one: TestClient) -> None:
    assert one.put(f"{URL}/work%20people", json={"content": "x"}).status_code == 200
    assert one.get(URL).json()["files"][0]["name"] == "work people"
    assert one.delete(f"{URL}/work%20people").status_code == 200


def test_accounts_never_see_or_delete_each_others_files(
    one: TestClient, two: TestClient,
) -> None:
    one.put(f"{URL}/glossary", json={"content": "Grasmere"})
    assert two.get(URL).json()["files"] == []
    assert two.delete(f"{URL}/glossary").status_code == 404
    assert one.get(URL).json()["files"][0]["content"] == "Grasmere"


def test_delete_removes_the_file(one: TestClient) -> None:
    one.put(f"{URL}/places", json={"content": "x"})
    resp = one.delete(f"{URL}/places")
    assert resp.status_code == 200
    assert resp.json() == {"deleted": True}
    assert one.get(URL).json()["files"] == []


def test_deleting_a_missing_file_is_404(one: TestClient) -> None:
    resp = one.delete(f"{URL}/nothing")
    assert resp.status_code == 404
    assert resp.json()["error"] == "not_found"


@pytest.mark.parametrize("body", [{}, {"content": 3}, {"content": None}, {"text": "x"}])
def test_put_needs_string_content(one: TestClient, body: dict) -> None:
    resp = one.put(f"{URL}/people", json=body)
    assert resp.status_code == 400
    assert resp.json()["error"] == "invalid_field"


def test_put_refuses_a_bad_name(one: TestClient) -> None:
    resp = one.put(f"{URL}/people.md", json={"content": "x"})
    assert resp.status_code == 400
    assert resp.json()["error"] == "invalid_name"


def test_put_refuses_a_file_over_the_cap(one: TestClient) -> None:
    resp = one.put(f"{URL}/big", json={"content": "a" * (MAX_FILE_BYTES + 1)})
    assert resp.status_code == 400
    assert resp.json()["error"] == "file_too_large"
    assert one.get(URL).json()["files"] == []


def test_put_refuses_a_file_that_would_fill_the_account(one: TestClient) -> None:
    for i in range(3):
        one.put(f"{URL}/f{i}", json={"content": "a" * MAX_FILE_BYTES})
    room = MAX_ACCOUNT_BYTES - 3 * MAX_FILE_BYTES
    resp = one.put(f"{URL}/last", json={"content": "a" * (room + 1)})
    assert resp.status_code == 400
    assert resp.json()["error"] == "account_full"


def test_a_demo_account_can_read_but_not_change_its_files() -> None:
    assert not is_demo_denied("GET", URL)
    assert is_demo_denied("PUT", f"{URL}/glossary")
    assert is_demo_denied("DELETE", f"{URL}/glossary")


def test_a_lone_surrogate_is_a_400_not_a_500(one: TestClient) -> None:
    resp = one.put(
        f"{URL}/people",
        content=b'{"content": "Ada \\ud800"}',
        headers={"content-type": "application/json"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "invalid_field"
