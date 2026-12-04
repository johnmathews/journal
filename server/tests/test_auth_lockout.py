"""Login lockout on a public login page (W23).

Five wrong passwords used to lock an account for 15 minutes for everyone, so
anyone who knew the owner's email could keep the owner out. Now:

- A browser that has logged in to an account before holds a signed
  ``login_device`` cookie for it. Its failures count on its own: five lock
  that browser out of that account for 15 minutes, and nobody else.
- Every other client shares the account's own counter, as before, so password
  guessing from unknown clients stays at five per 15 minutes in total.
- Failures from unknown clients never lock out a known browser.
- Demo accounts are never locked (W4) and never get the cookie.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest

from journal.auth import build_auth_middleware_stack
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.services.auth import LOGIN_DEVICE_COOKIE, AuthService
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from starlette.testclient import TestClient

_PASSWORD = "correct horse battery"
_OWNER = "owner@example.com"


class _Clock:
    """A settable clock for the lockout windows."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, minutes: float) -> None:
        self.now += timedelta(minutes=minutes)


# ── Fixtures ────────────────────────────────────────────────────────


@pytest.fixture
def factory(tmp_path: Path) -> ConnectionFactory:
    f = ConnectionFactory(tmp_path / "lockout.db")
    run_migrations(f.get())
    return f


@pytest.fixture
def user_repo(factory: ConnectionFactory) -> SQLiteUserRepository:
    return SQLiteUserRepository(factory)


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


@pytest.fixture
def auth(user_repo: SQLiteUserRepository, clock: _Clock) -> AuthService:
    return AuthService(user_repo=user_repo, secret_key="test-secret", clock=clock)


def _make_user(
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    email: str = _OWNER,
    *,
    is_demo: bool = False,
) -> int:
    user = auth.register_user(email, _PASSWORD, email.split("@")[0])
    user_repo.update_user(user.id, email_verified=True, is_demo=is_demo)
    return user.id


def _fail(auth: AuthService, times: int, device: str | None = None, email: str = _OWNER) -> None:
    for _ in range(times):
        with pytest.raises(ValueError, match="Invalid email or password"):
            auth.authenticate(email, "wrong password", device_token=device)


# ── The service ─────────────────────────────────────────────────────


def test_unknown_clients_cannot_lock_out_a_known_device(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    uid = _make_user(auth, user_repo)
    device = auth.issue_device_token(uid)

    _fail(auth, 50)

    assert auth.authenticate(_OWNER, _PASSWORD, device_token=device).id == uid


def test_unknown_clients_stay_bounded_together(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    """All clients without the cookie share one counter, so guessing stays
    at five per 15 minutes however many addresses an attacker uses."""
    _make_user(auth, user_repo)
    _fail(auth, 5)
    with pytest.raises(ValueError):
        auth.authenticate(_OWNER, _PASSWORD)


def test_unknown_client_lock_expires(
    auth: AuthService, user_repo: SQLiteUserRepository, clock: _Clock
) -> None:
    uid = _make_user(auth, user_repo)
    _fail(auth, 5)
    clock.advance(16)
    assert auth.authenticate(_OWNER, _PASSWORD).id == uid


def test_a_known_device_locks_only_itself(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    uid = _make_user(auth, user_repo)
    stolen = auth.issue_device_token(uid)
    mine = auth.issue_device_token(uid)

    _fail(auth, 5, device=stolen)

    with pytest.raises(ValueError):
        auth.authenticate(_OWNER, _PASSWORD, device_token=stolen)
    assert auth.authenticate(_OWNER, _PASSWORD, device_token=mine).id == uid
    assert auth.authenticate(_OWNER, _PASSWORD).id == uid


def test_a_device_lock_expires(
    auth: AuthService, user_repo: SQLiteUserRepository, clock: _Clock
) -> None:
    uid = _make_user(auth, user_repo)
    device = auth.issue_device_token(uid)
    _fail(auth, 5, device=device)
    clock.advance(16)
    assert auth.authenticate(_OWNER, _PASSWORD, device_token=device).id == uid


def test_a_device_success_clears_its_failures(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    uid = _make_user(auth, user_repo)
    device = auth.issue_device_token(uid)
    _fail(auth, 4, device=device)
    auth.authenticate(_OWNER, _PASSWORD, device_token=device)
    _fail(auth, 4, device=device)
    assert auth.authenticate(_OWNER, _PASSWORD, device_token=device).id == uid


def test_another_accounts_device_token_counts_as_unknown(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _make_user(auth, user_repo)
    other = _make_user(auth, user_repo, "other@example.com")
    foreign = auth.issue_device_token(other)

    _fail(auth, 5)

    with pytest.raises(ValueError):
        auth.authenticate(_OWNER, _PASSWORD, device_token=foreign)


@pytest.mark.parametrize("token", ["", "garbage", "a.b.c"])
def test_a_forged_device_token_counts_as_unknown(
    auth: AuthService, user_repo: SQLiteUserRepository, token: str
) -> None:
    _make_user(auth, user_repo)
    _fail(auth, 5)
    with pytest.raises(ValueError):
        auth.authenticate(_OWNER, _PASSWORD, device_token=token)


def test_a_token_signed_with_another_key_counts_as_unknown(
    auth: AuthService, user_repo: SQLiteUserRepository, clock: _Clock
) -> None:
    uid = _make_user(auth, user_repo)
    elsewhere = AuthService(user_repo=user_repo, secret_key="other-secret", clock=clock)
    token = elsewhere.issue_device_token(uid)
    _fail(auth, 5)
    with pytest.raises(ValueError):
        auth.authenticate(_OWNER, _PASSWORD, device_token=token)


def test_an_old_device_token_counts_as_unknown(
    auth: AuthService, user_repo: SQLiteUserRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    uid = _make_user(auth, user_repo)
    token = auth.issue_device_token(uid)
    monkeypatch.setattr("journal.services.auth.LOGIN_DEVICE_MAX_AGE_S", -1)
    _fail(auth, 5)
    with pytest.raises(ValueError):
        auth.authenticate(_OWNER, _PASSWORD, device_token=token)


def test_demo_accounts_are_still_never_locked(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    uid = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    _fail(auth, 10, email="pepys@demo.example")
    assert auth.authenticate("pepys@demo.example", _PASSWORD).id == uid


def test_a_weak_password_is_logged_on_login(
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Passwords set before the W6 policy are re-checked when they are used."""
    user = auth.register_user("weak@example.com", "qwertyuiop", "Weak")
    user_repo.update_user(user.id, email_verified=True)
    with caplog.at_level(logging.WARNING, logger="journal.services.auth"):
        auth.authenticate("weak@example.com", "qwertyuiop")
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(f"User {user.id}'s password" in m and "password policy" in m for m in warnings)
    assert not any("qwertyuiop" in m for m in warnings)  # never log the password


def test_a_strong_password_logs_no_warning(
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _make_user(auth, user_repo)
    with caplog.at_level(logging.WARNING, logger="journal.services.auth"):
        auth.authenticate(_OWNER, _PASSWORD)
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


# ── The login route ─────────────────────────────────────────────────


@pytest.fixture
def client(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> Generator[TestClient]:
    from mcp.server.mcpserver import MCPServer

    from journal.auth_api import register_auth_routes

    services: dict[str, Any] = {"auth_service": auth, "user_repo": user_repo}
    test_mcp = MCPServer("test-auth-lockout")
    register_auth_routes(test_mcp, lambda: services)
    app = build_auth_middleware_stack(test_mcp.streamable_http_app(), auth)
    with ContractTestClient(app, raise_server_exceptions=False) as tc:
        yield tc


def _login(client: TestClient, password: str, device: str | None = None) -> Any:
    headers = {"Cookie": f"{LOGIN_DEVICE_COOKIE}={device}"} if device else {}
    client.cookies.clear()
    return client.post(
        "/api/auth/login", json={"email": _OWNER, "password": password}, headers=headers
    )


def _device_cookie(resp: Any) -> str | None:
    for header in resp.headers.get_list("set-cookie"):
        if header.startswith(f"{LOGIN_DEVICE_COOKIE}="):
            return header
    return None


def test_login_sets_a_device_cookie_scoped_to_the_login_route(
    client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _make_user(auth, user_repo)
    resp = _login(client, _PASSWORD)
    assert resp.status_code == 200
    cookie = _device_cookie(resp)
    assert cookie is not None
    lowered = cookie.lower()
    assert "httponly" in lowered
    assert "secure" in lowered
    assert "samesite=strict" in lowered
    assert "path=/api/auth/login" in lowered
    assert "max-age=31536000" in lowered


def test_a_failed_login_sets_no_device_cookie(
    client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _make_user(auth, user_repo)
    resp = _login(client, "wrong password")
    assert resp.status_code == 401
    assert _device_cookie(resp) is None


def test_a_demo_login_sets_no_device_cookie(
    client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    client.cookies.clear()
    resp = client.post(
        "/api/auth/login", json={"email": "pepys@demo.example", "password": _PASSWORD}
    )
    assert resp.status_code == 200
    assert _device_cookie(resp) is None


def test_the_owner_logs_in_from_a_known_browser_during_an_attack(
    client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    """W23's acceptance: one client fails the owner's login many times, and
    the owner still logs in from another client."""
    _make_user(auth, user_repo)
    first = _login(client, _PASSWORD)
    cookie = _device_cookie(first)
    assert cookie is not None
    device = cookie.split(";", 1)[0].split("=", 1)[1]

    for _ in range(20):
        assert _login(client, "wrong password").status_code == 401
    assert _login(client, _PASSWORD).status_code == 401  # unknown clients: locked

    resp = _login(client, _PASSWORD, device=device)
    assert resp.status_code == 200
    assert _device_cookie(resp) is not None  # renewed on every login
