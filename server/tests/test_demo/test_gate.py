"""The demo account's refreshing window in the auth middleware (W16).

During the window the account's data routes answer 503 ``demo_refreshing``
(the webapp's refreshing page relies on it, ``webapp/docs/auth.md``), while
``GET /api/auth/me`` and ``POST /api/auth/logout`` stay open. Other accounts
are never affected.
"""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from journal.auth import build_auth_middleware_stack
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.services.auth import AuthService
from journal.services.demo.gate import DEMO_REFRESHING_BODY, DemoRefreshGate
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from starlette.requests import Request
    from starlette.testclient import TestClient

_PASSWORD = "correct horse battery"


@pytest.fixture
def user_repo(tmp_path: Path) -> SQLiteUserRepository:
    factory = ConnectionFactory(tmp_path / "gate.db")
    run_migrations(factory.get())
    return SQLiteUserRepository(factory)


@pytest.fixture
def auth(user_repo: SQLiteUserRepository) -> AuthService:
    return AuthService(user_repo=user_repo, secret_key="s")


def _session(auth: AuthService, email: str, *, is_demo: bool) -> tuple[int, str]:
    user = auth.register_user(email, _PASSWORD, email.split("@")[0])
    auth._repo.update_user(user.id, email_verified=True, is_demo=is_demo)  # type: ignore[attr-defined]
    return user.id, auth.create_session(user.id)


@pytest.fixture
def gate() -> DemoRefreshGate:
    return DemoRefreshGate()


@pytest.fixture
def client(auth: AuthService, gate: DemoRefreshGate) -> Generator[TestClient]:
    async def ok(request: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    app = Starlette(
        routes=[Route("/{path:path}", ok, methods=["GET", "POST", "PATCH", "DELETE"])]
    )
    with ContractTestClient(
        build_auth_middleware_stack(app, auth, refresh_gate=gate),
        raise_server_exceptions=False,
    ) as tc:
        yield tc


_DATA_ROUTES = [
    ("GET", "/api/users/me/preferences"),
    ("PATCH", "/api/users/me/preferences"),
    ("GET", "/api/entries"),
    ("GET", "/api/search"),
    ("GET", "/api/storylines"),
    ("GET", "/api/jobs/abc"),
]


@pytest.mark.parametrize(("method", "path"), _DATA_ROUTES)
def test_closed_demo_account_gets_503_refreshing(
    client: TestClient, auth: AuthService, gate: DemoRefreshGate, method: str, path: str
) -> None:
    uid, session = _session(auth, "pepys@demo.example", is_demo=True)
    gate.close(uid)
    resp = client.request(method, path, cookies={"session_id": session})
    assert resp.status_code == 503
    assert resp.json() == DEMO_REFRESHING_BODY
    assert resp.json()["message"] == "This demo is refreshing. Try again in a few minutes."
    assert resp.headers["retry-after"] == "60"


@pytest.mark.parametrize(
    ("method", "path"), [("PATCH", "/api/entries/1"), ("POST", "/api/conversations")]
)
def test_a_refused_write_stays_refused_while_refreshing(
    client: TestClient, auth: AuthService, gate: DemoRefreshGate, method: str, path: str
) -> None:
    """A demo write is never allowed (W21), so the window doesn't say "try again"."""
    uid, session = _session(auth, "pepys@demo.example", is_demo=True)
    gate.close(uid)
    resp = client.request(method, path, cookies={"session_id": session})
    assert resp.status_code == 403
    assert resp.json()["error"] == "demo_locked"


@pytest.mark.parametrize(
    ("method", "path"), [("GET", "/api/auth/me"), ("POST", "/api/auth/logout")]
)
def test_session_routes_stay_open_while_refreshing(
    client: TestClient, auth: AuthService, gate: DemoRefreshGate, method: str, path: str
) -> None:
    uid, session = _session(auth, "pepys@demo.example", is_demo=True)
    gate.close(uid)
    resp = client.request(method, path, cookies={"session_id": session})
    assert resp.status_code == 200


def test_reopened_account_is_served_again(
    client: TestClient, auth: AuthService, gate: DemoRefreshGate
) -> None:
    uid, session = _session(auth, "pepys@demo.example", is_demo=True)
    gate.close(uid)
    gate.open(uid)
    resp = client.get("/api/users/me/preferences", cookies={"session_id": session})
    assert resp.status_code == 200


def test_other_accounts_are_untouched_while_one_refreshes(
    client: TestClient, auth: AuthService, gate: DemoRefreshGate
) -> None:
    pepys, _ = _session(auth, "pepys@demo.example", is_demo=True)
    _, dorothy = _session(auth, "dorothy@demo.example", is_demo=True)
    _, owner = _session(auth, "owner@example.com", is_demo=False)
    gate.close(pepys)
    assert client.get("/api/entries", cookies={"session_id": dorothy}).status_code == 200
    assert client.get("/api/entries", cookies={"session_id": owner}).status_code == 200


def test_requests_are_counted_while_they_run(auth: AuthService) -> None:
    """A request that started before the close is waited for, not cut off."""
    gate = DemoRefreshGate()
    uid, session = _session(auth, "pepys@demo.example", is_demo=True)
    started = threading.Event()
    release = threading.Event()

    async def slow(request: Request) -> JSONResponse:
        started.set()
        while not release.is_set():
            time.sleep(0.01)
        return JSONResponse({"ok": True})

    app = Starlette(routes=[Route("/{path:path}", slow, methods=["GET"])])
    stack = build_auth_middleware_stack(app, auth, refresh_gate=gate)
    result: dict[str, int] = {}

    def call() -> None:
        with ContractTestClient(stack) as tc:
            result["status"] = tc.get("/api/entries", cookies={"session_id": session}).status_code

    t = threading.Thread(target=call)
    t.start()
    try:
        assert started.wait(5)
        gate.close(uid)
        assert gate.in_flight(uid) == 1
        assert gate.wait_drained(uid, timeout=0.05) is False
        release.set()
        assert gate.wait_drained(uid, timeout=5) is True
    finally:
        release.set()
        t.join(5)
    assert result["status"] == 200
    assert gate.in_flight(uid) == 0


def test_gate_does_not_count_non_demo_users(
    client: TestClient, auth: AuthService, gate: DemoRefreshGate
) -> None:
    uid, session = _session(auth, "owner@example.com", is_demo=False)
    gate.close(uid)  # never done in practice; the gate ignores non-demo users
    assert client.get("/api/entries", cookies={"session_id": session}).status_code == 200


def test_try_enter_refuses_after_close() -> None:
    gate = DemoRefreshGate()
    assert gate.try_enter(7) is True
    gate.close(7)
    assert gate.try_enter(7) is False
    gate.leave(7)
    assert gate.wait_drained(7, timeout=0) is True
