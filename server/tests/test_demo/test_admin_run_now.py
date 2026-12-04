"""``POST /api/admin/demo/run-now``: an admin starts a demo account's cycle (W16).

The cycle runs on the server's own maintenance thread; the route only
queues it. ``journal demo run-now`` (CLI) calls this route.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from journal.auth import build_auth_middleware_stack
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.services.auth import AuthService
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from starlette.testclient import TestClient

PATH = "/api/admin/demo/run-now"
_PASSWORD = "correct horse battery"


class FakeMaintenance:
    def __init__(self, running: bool = True) -> None:
        self.running = running
        self.requested: list[int] = []

    def is_running(self) -> bool:
        return self.running

    def request_run(self, user_id: int) -> bool:
        if user_id in self.requested:
            return False
        self.requested.append(user_id)
        return True


@pytest.fixture
def user_repo(tmp_path: Path) -> SQLiteUserRepository:
    factory = ConnectionFactory(tmp_path / "admin_demo.db")
    run_migrations(factory.get())
    return SQLiteUserRepository(factory)


@pytest.fixture
def auth(user_repo: SQLiteUserRepository) -> AuthService:
    return AuthService(user_repo=user_repo, secret_key="s")


@pytest.fixture
def services(auth: AuthService, user_repo: SQLiteUserRepository) -> dict[str, Any]:
    return {
        "auth_service": auth,
        "user_repo": user_repo,
        "demo_maintenance": FakeMaintenance(),
    }


@pytest.fixture
def client(services: dict[str, Any], auth: AuthService) -> Generator[TestClient]:
    from mcp.server.mcpserver import MCPServer

    from journal.api.admin_demo import register_admin_demo_routes

    mcp = MCPServer("test-admin-demo")
    register_admin_demo_routes(mcp, lambda: services)
    app = build_auth_middleware_stack(mcp.streamable_http_app(), auth)
    with ContractTestClient(app, raise_server_exceptions=False) as tc:
        yield tc


def _user(
    auth: AuthService,
    repo: SQLiteUserRepository,
    email: str,
    **flags: bool,
) -> tuple[int, str]:
    user = auth.register_user(email, _PASSWORD, email.split("@")[0])
    repo.update_user(user.id, email_verified=True, **flags)
    return user.id, auth.create_session(user.id)


def test_admin_queues_a_cycle_for_a_demo_account(
    client: TestClient,
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    services: dict[str, Any],
) -> None:
    _, admin = _user(auth, user_repo, "owner@example.com", is_admin=True)
    pepys, _ = _user(auth, user_repo, "pepys@demo.example", is_demo=True)

    resp = client.post(PATH, json={"user_id": pepys}, cookies={"session_id": admin})

    assert resp.status_code == 202
    assert resp.json() == {"user_id": pepys, "queued": True}
    assert services["demo_maintenance"].requested == [pepys]


def test_a_second_request_while_one_is_queued_is_a_conflict(
    client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _, admin = _user(auth, user_repo, "owner@example.com", is_admin=True)
    pepys, _ = _user(auth, user_repo, "pepys@demo.example", is_demo=True)
    client.post(PATH, json={"user_id": pepys}, cookies={"session_id": admin})
    resp = client.post(PATH, json={"user_id": pepys}, cookies={"session_id": admin})
    assert resp.status_code == 409
    assert resp.json()["error"] == "demo_cycle_pending"


def test_only_demo_accounts_can_be_run(
    client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    admin_id, admin = _user(auth, user_repo, "owner@example.com", is_admin=True)
    for target in (admin_id, 999):
        resp = client.post(PATH, json={"user_id": target}, cookies={"session_id": admin})
        assert resp.status_code == 404
        assert resp.json()["error"] == "not_a_demo_account"


def test_bad_body_is_400(
    client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _, admin = _user(auth, user_repo, "owner@example.com", is_admin=True)
    resp = client.post(PATH, json={"user_id": "2"}, cookies={"session_id": admin})
    assert resp.status_code == 400


def test_non_admins_are_refused(
    client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _, member = _user(auth, user_repo, "member@example.com")
    pepys, pepys_session = _user(auth, user_repo, "pepys@demo.example", is_demo=True)
    resp = client.post(PATH, json={"user_id": pepys}, cookies={"session_id": member})
    assert resp.status_code == 403
    resp = client.post(PATH, json={"user_id": pepys}, cookies={"session_id": pepys_session})
    assert resp.status_code == 403
    assert resp.json()["error"] == "demo_locked"


def test_503_when_the_feed_is_off(
    client: TestClient,
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    services: dict[str, Any],
) -> None:
    services["demo_maintenance"].running = False
    _, admin = _user(auth, user_repo, "owner@example.com", is_admin=True)
    pepys, _ = _user(auth, user_repo, "pepys@demo.example", is_demo=True)
    resp = client.post(PATH, json={"user_id": pepys}, cookies={"session_id": admin})
    assert resp.status_code == 503
    assert "DEMO_FEED_ENABLED" in resp.json()["message"]
