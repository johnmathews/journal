"""Demo accounts: shared logins that visitors may read but not change (W4, W21).

A demo account is a normal user with ``users.is_demo = 1``. Anyone with the
password shares its login, so:

- ``RequireAuthMiddleware`` answers 403 ``demo_locked`` on every write except
  logout and the appearance preferences, and on the reads listed in
  ``journal.demo_policy`` (fitness connections, admin, ``/mcp``). Every other
  read passes. ``tests/test_demo_free.py`` checks no allowed route pays a
  model provider, except search.
- ``PATCH /api/users/me/preferences`` accepts only the appearance keys.
- ``GET /api/users/me/preferences`` never shows Pushover keys.
- Wrong passwords never lock a demo account, so one visitor cannot keep the
  login closed to everyone else.
- Login answers "Invalid email or password" for locked and disabled accounts
  too, so the message never reveals that an email exists (F21).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from journal.auth import build_auth_middleware_stack
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.demo_policy import (
    DEMO_ALLOWED_MUTATIONS,
    DEMO_ALLOWED_WRITES,
    DEMO_PREFERENCE_KEYS,
    is_demo_denied,
)
from journal.services.auth import AuthService
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from starlette.requests import Request
    from starlette.testclient import TestClient

_GENERIC = "Invalid email or password"
_PASSWORD = "correct horse battery"


# ── Fixtures ────────────────────────────────────────────────────────


@pytest.fixture
def factory(tmp_path: Path) -> ConnectionFactory:
    f = ConnectionFactory(tmp_path / "demo_lock.db")
    run_migrations(f.get())
    return f


@pytest.fixture
def user_repo(factory: ConnectionFactory) -> SQLiteUserRepository:
    return SQLiteUserRepository(factory)


@pytest.fixture
def auth(user_repo: SQLiteUserRepository) -> AuthService:
    return AuthService(user_repo=user_repo, secret_key="test-secret")


def _make_user(
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    email: str,
    *,
    is_demo: bool = False,
) -> tuple[int, str]:
    """Register a verified user, return ``(user_id, session_id)``."""
    user = auth.register_user(email, _PASSWORD, email.split("@")[0])
    user_repo.update_user(user.id, email_verified=True, is_demo=is_demo)
    return user.id, auth.create_session(user.id)


# ── The flag itself ─────────────────────────────────────────────────


def test_new_users_are_not_demo(auth: AuthService) -> None:
    user = auth.register_user("new@example.com", _PASSWORD, "New")
    assert user.is_demo is False


def test_session_and_api_key_carry_the_demo_flag(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    uid, session_id = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    session_user = auth.validate_session(session_id)
    assert session_user is not None
    assert session_user.is_demo is True

    key, _info = auth.create_api_key(uid, "k")
    key_user = auth.validate_api_key(key)
    assert key_user is not None
    assert key_user.is_demo is True


# ── Lockout and login messages ──────────────────────────────────────


def test_wrong_passwords_never_lock_a_demo_account(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    for _ in range(6):
        with pytest.raises(ValueError, match=_GENERIC):
            auth.authenticate("pepys@demo.example", "wrong")
    assert auth.authenticate("pepys@demo.example", _PASSWORD).email == "pepys@demo.example"


def test_normal_accounts_still_lock(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _make_user(auth, user_repo, "owner@example.com")
    for _ in range(5):
        with pytest.raises(ValueError):
            auth.authenticate("owner@example.com", "wrong")
    with pytest.raises(ValueError):
        auth.authenticate("owner@example.com", _PASSWORD)


def test_locked_account_gets_the_same_message_as_an_unknown_email(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _make_user(auth, user_repo, "owner@example.com")
    for _ in range(5):
        with pytest.raises(ValueError):
            auth.authenticate("owner@example.com", "wrong")

    with pytest.raises(ValueError) as locked:
        auth.authenticate("owner@example.com", _PASSWORD)
    with pytest.raises(ValueError) as unknown:
        auth.authenticate("nobody@example.com", _PASSWORD)
    assert str(locked.value) == str(unknown.value) == _GENERIC


def test_disabled_account_gets_the_same_message_as_an_unknown_email(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    uid, _ = _make_user(auth, user_repo, "gone@example.com")
    user_repo.update_user(uid, is_active=False)
    with pytest.raises(ValueError) as disabled:
        auth.authenticate("gone@example.com", _PASSWORD)
    assert str(disabled.value) == _GENERIC


# ── Route locks in the middleware ───────────────────────────────────


def _concrete_path(template: str) -> str:
    """Fill a Starlette path template with sample values."""
    import re

    def fill(match: re.Match[str]) -> str:
        name, _, kind = match.group(1).partition(":")
        if kind == "int":
            return "1"
        if name == "source":
            return "garmin"
        return "sample"

    return re.sub(r"\{([^}]+)\}", fill, template)


def _real_routes() -> list[tuple[str, str, str]]:
    """``(name, method, concrete path)`` for every method of every server route."""
    from journal.mcp_server.app import mcp

    out: list[tuple[str, str, str]] = []
    for route in mcp._custom_starlette_routes:
        for method in sorted(set(route.methods or ()) - {"HEAD"}):
            out.append((route.name, method, _concrete_path(route.path)))
    return out


_DENIED_SAMPLES: list[tuple[str, str]] = [
    ("POST", "/api/auth/api-keys"),
    ("DELETE", "/api/auth/api-keys/1"),
    ("PATCH", "/api/auth/me"),
    ("POST", "/api/auth/resend-verification"),
    ("POST", "/api/notifications/test"),
    ("POST", "/api/notifications/validate"),
    ("POST", "/api/fitness/garmin/connect"),
    ("POST", "/api/fitness/garmin/connect/mfa"),
    ("POST", "/api/fitness/garmin/disconnect"),
    ("POST", "/api/fitness/garmin/reconnect"),
    ("GET", "/api/fitness/strava/authorize_url"),
    ("POST", "/api/fitness/strava/exchange"),
    ("POST", "/api/fitness/strava/disconnect"),
    ("POST", "/api/fitness/sync/garmin"),
    ("POST", "/api/fitness/backfill/garmin"),
    ("GET", "/api/admin/users"),
    ("PATCH", "/api/admin/users/1"),
    ("PATCH", "/api/settings/runtime"),
    ("PATCH", "/api/settings/pricing"),
    ("POST", "/mcp"),
]


@pytest.fixture
def echo_client(
    auth: AuthService,
) -> Generator[TestClient]:
    """The real auth middleware over an app that answers 200 on any path."""

    async def ok(request: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    app = Starlette(
        routes=[
            Route(
                "/{path:path}",
                ok,
                methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            )
        ]
    )
    with ContractTestClient(
        build_auth_middleware_stack(app, auth), raise_server_exceptions=False
    ) as tc:
        yield tc


@pytest.mark.parametrize(("method", "path"), _DENIED_SAMPLES)
def test_demo_user_gets_403_on_locked_routes(
    echo_client: TestClient,
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    method: str,
    path: str,
) -> None:
    _, demo_session = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    _, normal_session = _make_user(auth, user_repo, "owner@example.com")

    demo = echo_client.request(method, path, cookies={"session_id": demo_session})
    assert demo.status_code == 403, (method, path)
    assert demo.json() == {
        "error": "demo_locked",
        "message": "Locked in the demo account.",
    }

    normal = echo_client.request(method, path, cookies={"session_id": normal_session})
    assert normal.status_code == 200, (method, path)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/entries"),
        ("GET", "/api/entries/1"),
        ("GET", "/api/search"),
        ("GET", "/api/entities"),
        ("GET", "/api/storylines"),
        ("GET", "/api/conversations"),
        ("GET", "/api/dashboard/mood-trends"),
        ("GET", "/api/jobs"),
        ("GET", "/api/auth/me"),
        ("GET", "/api/auth/api-keys"),
        ("GET", "/api/fitness/sync/status"),
        ("GET", "/api/users/me/context-files"),
        ("PATCH", "/api/users/me/preferences"),
        ("POST", "/api/auth/logout"),
    ],
)
def test_demo_user_may_read_the_journal(
    echo_client: TestClient,
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    method: str,
    path: str,
) -> None:
    _, demo_session = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    resp = echo_client.request(method, path, cookies={"session_id": demo_session})
    assert resp.status_code == 200, (method, path)


#: Writes a demo visitor could make before W21; all are now refused.
_FORMER_DEMO_WRITES: list[tuple[str, str]] = [
    ("PATCH", "/api/entries/1"),
    ("DELETE", "/api/entries/1"),
    ("POST", "/api/entries/1/verify-doubts"),
    ("POST", "/api/entries/ingest/text"),
    ("POST", "/api/entries/ingest/file"),
    ("POST", "/api/entries/ingest/images"),
    ("POST", "/api/entries/ingest/audio"),
    ("POST", "/api/conversations"),
    ("POST", "/api/conversations/1/messages"),
    ("DELETE", "/api/conversations/1"),
    ("POST", "/api/search/answer"),
    ("POST", "/api/mood/backfill"),
    ("POST", "/api/entities/extract"),
    ("PATCH", "/api/entities/1"),
    ("DELETE", "/api/entities/1"),
    ("POST", "/api/entities/1/aliases"),
    ("POST", "/api/entities/merge"),
    ("POST", "/api/entities/1/quarantine"),
    ("POST", "/api/storylines"),
    ("PATCH", "/api/storylines/1"),
    ("DELETE", "/api/storylines/1"),
    ("PUT", "/api/storylines/1/anchors"),
    ("POST", "/api/storylines/1/refresh"),
    ("POST", "/api/storylines/1/chapters/1/read"),
]


@pytest.mark.parametrize(("method", "path"), _FORMER_DEMO_WRITES)
def test_demo_user_may_not_write(
    echo_client: TestClient,
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    method: str,
    path: str,
) -> None:
    """W21: the demo is read-only, so a visitor cannot change it or cause costs."""
    _, demo_session = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    _, normal_session = _make_user(auth, user_repo, "owner@example.com")

    demo = echo_client.request(method, path, cookies={"session_id": demo_session})
    assert demo.status_code == 403, (method, path)
    assert demo.json()["error"] == "demo_locked"

    normal = echo_client.request(method, path, cookies={"session_id": normal_session})
    assert normal.status_code == 200, (method, path)


def test_the_only_demo_writes_are_logout_and_preferences() -> None:
    assert {"api_auth_logout", "api_preferences_patch"} == DEMO_ALLOWED_MUTATIONS


def test_every_real_write_is_denied_to_a_demo_account_but_the_allowed_two() -> None:
    allowed = [
        (name, method, path)
        for name, method, path in _real_routes()
        if method in {"POST", "PUT", "PATCH", "DELETE"} and not is_demo_denied(method, path)
    ]
    assert sorted(name for name, _, _ in allowed) == [
        "api_auth_logout",
        "api_preferences_patch",
    ]


@pytest.mark.parametrize(
    "path", ["/api/auth/logout/", "/api/users/me/preferences/x", "/api/new-thing"]
)
def test_an_unknown_write_path_is_denied_by_default(path: str) -> None:
    assert is_demo_denied("POST", path)
    assert is_demo_denied("PATCH", path)


# ── Route classification ────────────────────────────────────────────


def test_allowed_mutations_are_real_routes_and_not_denied() -> None:
    real = {(name, method, path) for name, method, path in _real_routes()}
    names = {name for name, _, _ in real}
    assert sorted(DEMO_ALLOWED_MUTATIONS - names) == []
    contradictions = sorted(
        name
        for name, method, path in real
        if name in DEMO_ALLOWED_MUTATIONS and is_demo_denied(method, path)
    )
    assert contradictions == []
    real_writes = {(method, path) for _, method, path in real}
    assert sorted(DEMO_ALLOWED_WRITES - real_writes) == []


def test_every_denied_sample_is_a_real_route() -> None:
    """Guards the samples above against drifting away from real paths."""
    real = {(method, path) for _, method, path in _real_routes()}
    stale = [(m, p) for m, p in _DENIED_SAMPLES if (m, p) not in real and p != "/mcp"]
    assert stale == []


# ── Preferences ─────────────────────────────────────────────────────


@pytest.fixture
def prefs_client(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> Generator[TestClient]:
    from mcp.server.mcpserver import MCPServer

    from journal.api.users import register_users_routes

    services: dict[str, Any] = {"user_repo": user_repo, "auth_service": auth}
    test_mcp = MCPServer("test-demo-prefs")
    register_users_routes(test_mcp, lambda: services)  # type: ignore[arg-type,return-value]
    app = build_auth_middleware_stack(test_mcp.streamable_http_app(), auth)
    with ContractTestClient(app, raise_server_exceptions=False) as tc:
        yield tc


def test_demo_user_may_set_appearance_preferences(
    prefs_client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _, session = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    body = {key: "x" for key in DEMO_PREFERENCE_KEYS}
    resp = prefs_client.patch(
        "/api/users/me/preferences", json=body, cookies={"session_id": session}
    )
    assert resp.status_code == 200
    assert resp.json()["preferences"] == body


@pytest.mark.parametrize(
    "key", ["pushover_user_key", "pushover_app_token", "notif_job_failed", "anything_else"]
)
def test_demo_user_may_not_set_other_preferences(
    prefs_client: TestClient,
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    key: str,
) -> None:
    uid, session = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    resp = prefs_client.patch(
        "/api/users/me/preferences",
        json={"accent": "teal", key: "x"},
        cookies={"session_id": session},
    )
    assert resp.status_code == 403
    assert resp.json()["error"] == "demo_locked"
    # Nothing in the rejected body was written, not even the allowed key.
    assert user_repo.get_preferences(uid) == {}


def test_demo_user_never_sees_pushover_keys(
    prefs_client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    uid, session = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    user_repo.set_preference(uid, "pushover_user_key", "u-secret")
    user_repo.set_preference(uid, "pushover_app_token", "a-secret")
    user_repo.set_preference(uid, "accent", "teal")

    resp = prefs_client.get("/api/users/me/preferences", cookies={"session_id": session})
    assert resp.status_code == 200
    assert resp.json()["preferences"] == {"accent": "teal"}


def test_normal_user_still_sets_any_preference(
    prefs_client: TestClient, auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    _, session = _make_user(auth, user_repo, "owner@example.com")
    resp = prefs_client.patch(
        "/api/users/me/preferences",
        json={"pushover_user_key": "mine"},
        cookies={"session_id": session},
    )
    assert resp.status_code == 200
    assert resp.json()["preferences"]["pushover_user_key"] == "mine"


# ── Review fixes: timing, and admin + demo in the database ──────────


@pytest.mark.parametrize("case", ["unknown", "locked", "disabled", "wrong_password"])
def test_every_login_failure_pays_for_a_password_hash(
    auth: AuthService,
    user_repo: SQLiteUserRepository,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """Failures must cost the same Argon2 work, or response time reveals which
    emails exist even though the message is the same (F21)."""
    uid, _ = _make_user(auth, user_repo, "owner@example.com")
    if case == "locked":
        for _ in range(5):
            with pytest.raises(ValueError):
                auth.authenticate("owner@example.com", "wrong")
    if case == "disabled":
        user_repo.update_user(uid, is_active=False)

    calls: list[str] = []
    real_verify = auth.verify_password

    def counting_verify(stored: str, password: str) -> bool:
        calls.append(password)
        return real_verify(stored, password)

    monkeypatch.setattr(auth, "verify_password", counting_verify)
    email = "nobody@example.com" if case == "unknown" else "owner@example.com"
    password = "wrong" if case == "wrong_password" else _PASSWORD
    with pytest.raises(ValueError, match=_GENERIC):
        auth.authenticate(email, password)
    assert len(calls) == 1


def test_database_refuses_an_admin_demo_account(
    auth: AuthService, user_repo: SQLiteUserRepository
) -> None:
    """Enforced in SQLite, so two concurrent PATCHes cannot both pass a check."""
    import sqlite3

    uid, _ = _make_user(auth, user_repo, "pepys@demo.example", is_demo=True)
    with pytest.raises(sqlite3.IntegrityError, match="admin_and_demo"):
        user_repo.update_user(uid, is_admin=True)
    user_repo.create_user("x@example.com", "X", is_admin=True)  # admin alone is fine
    with pytest.raises(sqlite3.IntegrityError, match="admin_and_demo"):
        user_repo.connection.execute(
            "INSERT INTO users (email, display_name, is_admin, is_demo, created_at, updated_at)"
            " VALUES ('y@example.com', 'Y', 1, 1, '', '')"
        )
    assert user_repo.get_user_by_id(uid).is_admin is False  # type: ignore[union-attr]
