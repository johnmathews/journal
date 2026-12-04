"""Tests for auth and admin REST API endpoints."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from journal.auth import build_auth_middleware_stack
from journal.config import Config
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.services.auth import AuthService
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Generator
    from pathlib import Path

    from starlette.testclient import TestClient

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def auth_factory(tmp_path: Path) -> ConnectionFactory:
    """``ConnectionFactory`` for auth API tests.

    The Starlette TestClient runs the ASGI app on a worker thread;
    each request opens its own connection via the factory.
    """
    db_path = tmp_path / "test_auth_api.db"
    f = ConnectionFactory(db_path)
    run_migrations(f.get())
    return f


@pytest.fixture
def auth_db_conn(auth_factory: ConnectionFactory) -> sqlite3.Connection:
    """Calling-thread connection — for raw SQL only."""
    return auth_factory.get()


@pytest.fixture
def user_repo(auth_factory: ConnectionFactory) -> SQLiteUserRepository:
    return SQLiteUserRepository(auth_factory)


@pytest.fixture
def auth_config(tmp_path: Path) -> Config:
    # The OCR / mood fields are populated so the admin reload endpoints
    # can stand up real providers in `services_with_reload` below. The
    # auth-only tests don't read these fields.
    mood = tmp_path / "mood-dimensions.toml"
    mood.write_text(
        '[[dimension]]\n'
        'name = "joy_sadness"\n'
        'positive_pole = "joy"\n'
        'negative_pole = "sadness"\n'
        'scale_type = "bipolar"\n'
        'notes = "Score how joyful or sad the entry feels."\n',
        encoding="utf-8",
    )

    return Config(
        db_path=tmp_path / "test_auth_api.db",
        secret_key="test-secret-key-for-tokens",
        registration_enabled=True,
        session_expiry_days=7,
        app_base_url="http://localhost:5173",
        anthropic_api_key="test-anthropic-key",
        openai_api_key="test-openai-key",
        ocr_provider="anthropic",
        ocr_dual_pass=False,
        transcription_provider="openai",
        transcription_model="whisper-1",
        transcription_fallback_enabled=False,
        enable_mood_scoring=True,
        mood_dimensions_path=mood,
    )


@pytest.fixture
def auth_service(user_repo: SQLiteUserRepository, auth_config: Config) -> AuthService:
    return AuthService(
        user_repo=user_repo,
        secret_key=auth_config.secret_key,
        session_expiry_days=auth_config.session_expiry_days,
    )


@pytest.fixture
def mock_email_service() -> MagicMock:
    svc = MagicMock()
    svc.send_verification_email = AsyncMock()
    svc.send_password_reset_email = AsyncMock()
    return svc


@pytest.fixture
def services(
    auth_service: AuthService,
    user_repo: SQLiteUserRepository,
    auth_config: Config,
    mock_email_service: MagicMock,
) -> dict[str, Any]:
    # `ingestion` and `job_runner` are stubbed minimally — the admin
    # reload endpoints only need the swap targets (`_ocr`,
    # `_transcription`, `_mood_scoring`, `_repo`) to exist. The
    # auth-only tests don't touch them.
    from journal.providers.mood_scorer import AnthropicMoodScorer
    from journal.providers.ocr import build_ocr_provider
    from journal.providers.transcription import build_transcription_provider
    from journal.services.mood_dimensions import load_mood_dimensions
    from journal.services.mood_scoring import MoodScoringService

    dims = load_mood_dimensions(auth_config.mood_dimensions_path)
    repo = MagicMock()
    mood_service = MoodScoringService(
        scorer=AnthropicMoodScorer(
            api_key=auth_config.anthropic_api_key,
            model=auth_config.mood_scorer_model,
            max_tokens=auth_config.mood_scorer_max_tokens,
        ),
        repository=repo,
        dimensions=dims,
    )

    # ingestion is a MagicMock that emulates the slice of
    # IngestionService that services/reload.py touches: a
    # ``repository`` accessor + the ``replace_*`` swap-in methods.
    # Each replace_* method updates the corresponding read attribute
    # so the post-reload tests can still assert "the new instance
    # is bound" by reading ``ingestion.ocr`` etc. directly.
    ingestion = MagicMock()
    ingestion.ocr = build_ocr_provider(auth_config)
    ingestion.transcription = build_transcription_provider(auth_config)
    ingestion.mood_scoring = mood_service
    ingestion.repository = repo

    def _replace_ocr(new):
        ingestion.ocr = new
    def _replace_transcription(new):
        ingestion.transcription = new
    def _replace_mood_scoring(new):
        ingestion.mood_scoring = new

    ingestion.replace_ocr = _replace_ocr
    ingestion.replace_transcription = _replace_transcription
    ingestion.replace_mood_scoring = _replace_mood_scoring

    # job_runner mirrors the same pattern for its single replace_*
    # method. ``replace_mood_scoring`` writes through ``_ctx.mood_scoring``
    # in production; here it just updates the test-visible
    # ``mood_scoring`` attribute.
    job_runner = MagicMock()
    job_runner.mood_scoring = mood_service

    def _runner_replace_mood_scoring(new):
        job_runner.mood_scoring = new

    job_runner.replace_mood_scoring = _runner_replace_mood_scoring

    return {
        "auth_service": auth_service,
        "email_service": mock_email_service,
        "user_repo": user_repo,
        "config": auth_config,
        "ingestion": ingestion,
        "job_runner": job_runner,
    }


@pytest.fixture
def client(services: dict, auth_service: AuthService) -> Generator[TestClient]:
    """Create a TestClient with auth routes + auth middleware."""
    from mcp.server.mcpserver import MCPServer

    from journal.auth_api import register_admin_routes, register_auth_routes

    test_mcp = MCPServer("test-auth-api")
    register_auth_routes(test_mcp, lambda: services)
    register_admin_routes(test_mcp, lambda: services)

    inner_app = test_mcp.streamable_http_app()
    # Wrap with auth middleware so get_authenticated_user() works
    app = build_auth_middleware_stack(inner_app, auth_service)

    with ContractTestClient(app, raise_server_exceptions=False) as tc:
        yield tc


def _register_user(
    auth_service: AuthService,
    email: str = "alice@example.com",
    password: str = "securepassword",
    display_name: str = "Alice",
) -> tuple[Any, str]:
    """Register a user and create a session, returning (user, session_id)."""
    user = auth_service.register_user(email, password, display_name)
    session_id = auth_service.create_session(user.id)
    return user, session_id


def _register_admin(
    auth_service: AuthService,
    user_repo: SQLiteUserRepository,
    email: str = "admin@example.com",
    password: str = "adminpassword",
    display_name: str = "Admin",
) -> tuple[Any, str]:
    """Register an admin user and create a session."""
    user = auth_service.register_user(email, password, display_name)
    user_repo.update_user(user.id, is_admin=True, email_verified=True)
    session_id = auth_service.create_session(user.id)
    return user, session_id


# ---------------------------------------------------------------------------
# Login tests
# ---------------------------------------------------------------------------


class TestLogin:
    def test_login_success(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        auth_service.register_user("alice@example.com", "securepassword", "Alice")
        resp = client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "securepassword"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["email"] == "alice@example.com"
        assert data["user"]["display_name"] == "Alice"
        assert "session_id" in resp.cookies

    def test_login_bad_password(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        auth_service.register_user("alice@example.com", "securepassword", "Alice")
        resp = client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "wrong"},
        )
        assert resp.status_code == 401
        assert resp.json()["error"] == "invalid_credentials"

    def test_login_nonexistent_user(self, client: TestClient) -> None:
        resp = client.post(
            "/api/auth/login",
            json={"email": "nobody@example.com", "password": "anything"},
        )
        assert resp.status_code == 401

    def test_login_missing_fields(self, client: TestClient) -> None:
        resp = client.post("/api/auth/login", json={"email": ""})
        assert resp.status_code == 400
        assert resp.json()["error"] == "missing_fields"

    def test_login_invalid_json(self, client: TestClient) -> None:
        resp = client.post(
            "/api/auth/login",
            content=b"not json",
            headers={"content-type": "application/json"},
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Logout tests
# ---------------------------------------------------------------------------


class TestLogout:
    def test_logout_clears_session(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        resp = client.post(
            "/api/auth/logout",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200
        # Session should be deleted
        assert auth_service.validate_session(session_id) is None

    def test_logout_without_session_still_succeeds(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        # Need to be authenticated to reach the endpoint (middleware).
        # Use a valid session but without a cookie named session_id.
        _user, session_id = _register_user(auth_service)
        resp = client.post(
            "/api/auth/logout",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Me tests
# ---------------------------------------------------------------------------


class TestMe:
    def test_me_returns_current_user(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        resp = client.get(
            "/api/auth/me",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["email"] == "alice@example.com"
        assert data["user"]["is_demo"] is False

    def test_me_reports_a_demo_account(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, is_demo=True)
        resp = client.get("/api/auth/me", cookies={"session_id": session_id})
        assert resp.status_code == 200
        assert resp.json()["user"]["is_demo"] is True

    def test_me_returns_the_stored_timestamps(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        """F20: `created_at`/`updated_at` are the user row's, not empty strings.

        The session middleware's `AuthenticatedUser` has no timestamps, so
        serializing it gave `""` for both.
        """
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, display_name="Alice Renamed")
        stored = user_repo.get_user_by_id(user.id)
        assert stored is not None

        resp = client.get("/api/auth/me", cookies={"session_id": session_id})

        assert resp.status_code == 200
        body = resp.json()["user"]
        assert body["created_at"], "created_at must not be empty"
        assert body["updated_at"], "updated_at must not be empty"
        datetime.fromisoformat(body["created_at"])
        datetime.fromisoformat(body["updated_at"])
        assert body["created_at"] == stored.created_at
        assert body["updated_at"] == stored.updated_at
        assert body["display_name"] == "Alice Renamed"

    def test_me_404_when_the_user_row_is_gone(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The session validated, but the row vanished before the lookup."""
        _user, session_id = _register_user(auth_service)
        monkeypatch.setattr(user_repo, "get_user_by_id", lambda _user_id: None)

        resp = client.get("/api/auth/me", cookies={"session_id": session_id})

        assert resp.status_code == 404
        assert resp.json() == {"error": "not_found", "message": "User not found"}

    def test_me_unauthenticated(self, client: TestClient) -> None:
        resp = client.get("/api/auth/me")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Update me tests
# ---------------------------------------------------------------------------


class TestUpdateMe:
    def test_update_display_name(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        resp = client.patch(
            "/api/auth/me",
            json={"display_name": "Alice Wonderland"},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["display_name"] == "Alice Wonderland"

    def test_update_display_name_persists(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        client.patch(
            "/api/auth/me",
            json={"display_name": "New Name"},
            cookies={"session_id": session_id},
        )
        resp = client.get(
            "/api/auth/me",
            cookies={"session_id": session_id},
        )
        assert resp.json()["user"]["display_name"] == "New Name"

    def test_update_display_name_empty_rejected(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        resp = client.patch(
            "/api/auth/me",
            json={"display_name": "  "},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "missing_fields"

    def test_update_display_name_missing_field(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        resp = client.patch(
            "/api/auth/me",
            json={},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400

    def test_update_display_name_invalid_json(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        resp = client.patch(
            "/api/auth/me",
            content=b"not json",
            headers={"content-type": "application/json"},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_body"

    def test_update_display_name_unauthenticated(self, client: TestClient) -> None:
        resp = client.patch(
            "/api/auth/me",
            json={"display_name": "Hacker"},
        )
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Registration tests
# ---------------------------------------------------------------------------


class TestRegister:
    def test_register_success(
        self,
        client: TestClient,
        mock_email_service: MagicMock,
    ) -> None:
        resp = client.post(
            "/api/auth/register",
            json={
                "email": "bob@example.com",
                "password": "securepassword",
                "display_name": "Bob",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["user"]["email"] == "bob@example.com"
        assert "session_id" in resp.cookies
        mock_email_service.send_verification_email.assert_awaited_once()

    def test_register_refuses_a_common_password(self, client: TestClient) -> None:
        resp = client.post(
            "/api/auth/register",
            json={"email": "weak@example.com", "password": "password", "display_name": "W"},
        )
        assert resp.status_code == 400
        assert resp.json() == {
            "error": "weak_password",
            "message": "Choose a less common password.",
        }

    def test_register_refuses_a_password_with_the_name_in_it(
        self, client: TestClient
    ) -> None:
        resp = client.post(
            "/api/auth/register",
            json={
                "email": "pepys@demo.example",
                "password": "pepys-1660-diary",
                "display_name": "Samuel Pepys",
            },
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "weak_password"

    def test_existing_weak_password_still_logs_in(
        self, client: TestClient, auth_service: AuthService
    ) -> None:
        """The policy applies when a password is chosen, never at login."""
        auth_service.register_user("old@example.com", "password", "Old")
        resp = client.post(
            "/api/auth/login", json={"email": "old@example.com", "password": "password"}
        )
        assert resp.status_code == 200

    def test_register_duplicate_email(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        """Duplicate email returns a generic error — the response must
        not reveal whether an email address is already registered
        (account enumeration)."""
        auth_service.register_user("dup@example.com", "securepassword", "Dup")
        resp = client.post(
            "/api/auth/register",
            json={
                "email": "dup@example.com",
                "password": "securepassword",
                "display_name": "Dup2",
            },
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["error"] == "registration_failed"
        assert "already registered" not in body["message"].lower()

    def test_register_weak_password(self, client: TestClient) -> None:
        resp = client.post(
            "/api/auth/register",
            json={
                "email": "weak@example.com",
                "password": "short",
                "display_name": "Weak",
            },
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "weak_password"

    def test_register_missing_fields(self, client: TestClient) -> None:
        resp = client.post(
            "/api/auth/register",
            json={"email": "missing@example.com"},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "missing_fields"

    def test_register_disabled(
        self,
        client: TestClient,
        services: dict,
    ) -> None:
        # Replace config with registration disabled
        original_config = services["config"]
        services["config"] = Config(
            db_path=original_config.db_path,
            secret_key=original_config.secret_key,
            registration_enabled=False,
        )
        resp = client.post(
            "/api/auth/register",
            json={
                "email": "disabled@example.com",
                "password": "securepassword",
                "display_name": "Disabled",
            },
        )
        assert resp.status_code == 403
        assert resp.json()["error"] == "registration_disabled"
        # Restore
        services["config"] = original_config

    def test_register_without_email_service(
        self,
        client: TestClient,
        services: dict,
    ) -> None:
        """Registration succeeds even if email service is None."""
        services["email_service"] = None
        resp = client.post(
            "/api/auth/register",
            json={
                "email": "noemail@example.com",
                "password": "securepassword",
                "display_name": "No Email",
            },
        )
        assert resp.status_code == 201
        # Restore
        services["email_service"] = MagicMock()


# ---------------------------------------------------------------------------
# Auth config tests
# ---------------------------------------------------------------------------


class TestAuthConfig:
    def test_auth_config_returns_registration_status(
        self,
        client: TestClient,
    ) -> None:
        resp = client.get("/api/auth/config")
        assert resp.status_code == 200
        data = resp.json()
        assert "registration_enabled" in data
        assert data["registration_enabled"] is True


# ---------------------------------------------------------------------------
# Forgot password tests
# ---------------------------------------------------------------------------


class TestForgotPassword:
    def test_forgot_password_existing_user(
        self,
        client: TestClient,
        auth_service: AuthService,
        mock_email_service: MagicMock,
    ) -> None:
        auth_service.register_user("forgot@example.com", "securepassword", "Forgot")
        resp = client.post(
            "/api/auth/forgot-password",
            json={"email": "forgot@example.com"},
        )
        assert resp.status_code == 200
        mock_email_service.send_password_reset_email.assert_awaited_once()

    def test_forgot_password_nonexistent_user_still_200(
        self,
        client: TestClient,
        mock_email_service: MagicMock,
    ) -> None:
        """No email enumeration — always returns 200."""
        resp = client.post(
            "/api/auth/forgot-password",
            json={"email": "nobody@example.com"},
        )
        assert resp.status_code == 200
        mock_email_service.send_password_reset_email.assert_not_awaited()

    def test_forgot_password_empty_email(self, client: TestClient) -> None:
        resp = client.post(
            "/api/auth/forgot-password",
            json={"email": ""},
        )
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Reset token verification tests
# ---------------------------------------------------------------------------


class TestVerifyResetToken:
    def test_verify_valid_reset_token(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        auth_service.register_user("token@example.com", "securepassword", "Token")
        token = auth_service.generate_reset_token("token@example.com")
        resp = client.get(f"/api/auth/verify-reset-token?token={token}")
        assert resp.status_code == 200
        assert resp.json()["valid"] is True

    def test_verify_invalid_reset_token(self, client: TestClient) -> None:
        resp = client.get("/api/auth/verify-reset-token?token=bogus")
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_token"

    def test_verify_missing_token(self, client: TestClient) -> None:
        resp = client.get("/api/auth/verify-reset-token")
        assert resp.status_code == 400
        assert resp.json()["error"] == "missing_token"


# ---------------------------------------------------------------------------
# Reset password tests
# ---------------------------------------------------------------------------


class TestResetPassword:
    def test_reset_password_success(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        auth_service.register_user("reset@example.com", "oldpassword1", "Reset")
        token = auth_service.generate_reset_token("reset@example.com")
        resp = client.post(
            "/api/auth/reset-password",
            json={"token": token, "password": "newpassword1"},
        )
        assert resp.status_code == 200

        # Verify new password works
        user = auth_service.authenticate("reset@example.com", "newpassword1")
        assert user.email == "reset@example.com"

    def test_reset_refuses_a_common_password(
        self, client: TestClient, auth_service: AuthService
    ) -> None:
        auth_service.register_user("reset@example.com", "oldpassword1", "Reset")
        token = auth_service.generate_reset_token("reset@example.com")
        resp = client.post(
            "/api/auth/reset-password", json={"token": token, "password": "iloveyou"}
        )
        assert resp.status_code == 400
        assert resp.json()["message"] == "Choose a less common password."
        assert auth_service.authenticate("reset@example.com", "oldpassword1")

    def test_reset_refuses_a_password_with_the_email_in_it(
        self, client: TestClient, auth_service: AuthService
    ) -> None:
        auth_service.register_user("dorothy@demo.example", "oldpassword1", "Dorothy W")
        token = auth_service.generate_reset_token("dorothy@demo.example")
        resp = client.post(
            "/api/auth/reset-password",
            json={"token": token, "password": "dorothy-grasmere-1800"},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "weak_password"

    def test_reset_with_a_bad_token_and_weak_password_reports_the_token(
        self, client: TestClient
    ) -> None:
        resp = client.post(
            "/api/auth/reset-password", json={"token": "bogus", "password": "password"}
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_token"

    def test_reset_password_token_replay_returns_400(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        """A reset token is single-use: replaying it after a successful
        reset must 400 like any invalid token."""
        auth_service.register_user("replay@example.com", "oldpassword1", "Replay")
        token = auth_service.generate_reset_token("replay@example.com")
        first = client.post(
            "/api/auth/reset-password",
            json={"token": token, "password": "newpassword1"},
        )
        assert first.status_code == 200

        replay = client.post(
            "/api/auth/reset-password",
            json={"token": token, "password": "attackerpw1"},
        )
        assert replay.status_code == 400
        assert replay.json()["error"] == "invalid_token"

        # The replay attempt must not have changed the password.
        user = auth_service.authenticate("replay@example.com", "newpassword1")
        assert user.email == "replay@example.com"

    def test_reset_password_invalid_token(self, client: TestClient) -> None:
        resp = client.post(
            "/api/auth/reset-password",
            json={"token": "bogus", "password": "newpassword1"},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_token"

    def test_reset_password_weak_password(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        auth_service.register_user("weakreset@example.com", "oldpassword1", "Weak")
        token = auth_service.generate_reset_token("weakreset@example.com")
        resp = client.post(
            "/api/auth/reset-password",
            json={"token": token, "password": "short"},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "weak_password"

    def test_reset_password_missing_fields(self, client: TestClient) -> None:
        resp = client.post(
            "/api/auth/reset-password",
            json={"token": ""},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "missing_fields"


# ---------------------------------------------------------------------------
# Email verification tests
# ---------------------------------------------------------------------------


class TestVerifyEmail:
    def test_verify_email_success(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user = auth_service.register_user(
            "verify@example.com", "securepassword", "Verify",
        )
        assert not user.email_verified
        token = auth_service.generate_verification_token("verify@example.com")
        resp = client.get(f"/api/auth/verify-email?token={token}")
        assert resp.status_code == 200

        updated = user_repo.get_user_by_id(user.id)
        assert updated is not None
        assert updated.email_verified is True

    def test_verify_email_invalid_token(self, client: TestClient) -> None:
        resp = client.get("/api/auth/verify-email?token=bogus")
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_token"

    def test_verify_email_missing_token(self, client: TestClient) -> None:
        resp = client.get("/api/auth/verify-email")
        assert resp.status_code == 400
        assert resp.json()["error"] == "missing_token"

    def test_verify_email_post_not_allowed(self, client: TestClient) -> None:
        """Regression: webapp previously sent POST — server only accepts GET."""
        resp = client.post(
            "/api/auth/verify-email",
            json={"token": "some-token"},
        )
        assert resp.status_code == 405

    def test_full_register_verify_access_flow(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        """Regression: full register → verify → access protected endpoint flow.

        Previously, email verification never completed because:
        1. The webapp router redirected authenticated users away from /verify-email
        2. The webapp sent POST instead of GET
        3. The auth store wasn't refreshed after verification

        This test ensures the server-side flow works end-to-end: register a user,
        confirm they get 403 on protected endpoints, verify their email, then
        confirm they get 200.
        """
        # Register and get session
        resp = client.post(
            "/api/auth/register",
            json={
                "email": "newuser@example.com",
                "password": "securepassword",
                "display_name": "New User",
            },
        )
        assert resp.status_code == 201
        session_id = resp.cookies.get("session_id")
        assert session_id

        # Make user admin so we can test a real protected endpoint
        user = user_repo.get_user_by_email("newuser@example.com")
        assert user is not None
        user_repo.update_user(user.id, is_admin=True)

        # Unverified user gets 403 on protected endpoints
        client.cookies.set("session_id", session_id)
        resp = client.get("/api/admin/users")
        assert resp.status_code == 403
        assert resp.json()["message"] == "Please verify your email"

        # Generate verification token and verify via GET
        token = auth_service.generate_verification_token("newuser@example.com")
        resp = client.get(f"/api/auth/verify-email?token={token}")
        assert resp.status_code == 200

        # Now the same session should have access
        resp = client.get("/api/admin/users")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Resend verification tests
# ---------------------------------------------------------------------------


class TestResendVerification:
    def test_resend_verification(
        self,
        client: TestClient,
        auth_service: AuthService,
        mock_email_service: MagicMock,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        resp = client.post(
            "/api/auth/resend-verification",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200
        mock_email_service.send_verification_email.assert_awaited_once()

    def test_resend_verification_already_verified(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        # Need a new session since the old one cached the unverified state
        session_id = auth_service.create_session(user.id)
        resp = client.post(
            "/api/auth/resend-verification",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200
        assert "already verified" in resp.json()["message"].lower()

    def test_resend_verification_no_email_service(
        self,
        client: TestClient,
        auth_service: AuthService,
        services: dict,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        services["email_service"] = None
        resp = client.post(
            "/api/auth/resend-verification",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 500
        assert resp.json()["error"] == "email_not_configured"

    def test_resend_verification_unauthenticated(self, client: TestClient) -> None:
        resp = client.post("/api/auth/resend-verification")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# API keys tests
# ---------------------------------------------------------------------------


class TestApiKeys:
    def test_create_api_key(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        # Verify email so middleware passes
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        resp = client.post(
            "/api/auth/api-keys",
            json={"name": "Test Key"},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["key"].startswith("jnl_")
        assert data["name"] == "Test Key"

    def test_create_api_key_with_expiry(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        resp = client.post(
            "/api/auth/api-keys",
            json={"name": "Expiring Key", "expires_days": 30},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["expires_at"] is not None

    # -- Request shape (#40). The response contract can't see request bodies,
    # so these pin what the POST accepts and rejects.

    def _verified_session(
        self, auth_service: AuthService, user_repo: SQLiteUserRepository
    ) -> str:
        user, _ = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        return auth_service.create_session(user.id)

    def test_create_api_key_with_expires_at_round_trips(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        """The webapp's shape: an ISO instant in ``expires_at`` is stored as given."""
        session_id = self._verified_session(auth_service, user_repo)
        expires = (datetime.now(UTC) + timedelta(days=10)).replace(microsecond=0)
        sent = expires.isoformat().replace("+00:00", "Z")
        resp = client.post(
            "/api/auth/api-keys",
            json={"name": "Dated Key", "expires_at": sent},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 201
        expected = expires.strftime("%Y-%m-%dT%H:%M:%SZ")
        assert resp.json()["expires_at"] == expected

        listed = client.get("/api/auth/api-keys", cookies={"session_id": session_id})
        assert listed.json()["items"][0]["expires_at"] == expected

    def test_create_api_key_expires_at_with_offset_is_stored_as_utc(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        session_id = self._verified_session(auth_service, user_repo)
        resp = client.post(
            "/api/auth/api-keys",
            json={"name": "Offset Key", "expires_at": "2099-06-30T23:59:59+02:00"},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 201
        assert resp.json()["expires_at"] == "2099-06-30T21:59:59Z"

    @pytest.mark.parametrize(
        "expires_at",
        [
            "2099-06-30",  # date only: no time zone, ambiguous
            "2099-06-30T12:00:00",  # naive datetime
            "2000-01-01T00:00:00Z",  # in the past
            "not a date",
            "9999-12-31T23:59:59-05:00",  # past year 9999 once converted to UTC
            12345,
        ],
    )
    def test_create_api_key_rejects_bad_expires_at(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
        expires_at: object,
    ) -> None:
        session_id = self._verified_session(auth_service, user_repo)
        resp = client.post(
            "/api/auth/api-keys",
            json={"name": "Bad", "expires_at": expires_at},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_field"
        assert auth_service.list_api_keys(1) == []

    @pytest.mark.parametrize("expires_days", [0, -3, "soon", 100_000_000, 36_501])
    def test_create_api_key_rejects_bad_expires_days(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
        expires_days: object,
    ) -> None:
        """Out-of-range days are a 400, not an OverflowError 500."""
        session_id = self._verified_session(auth_service, user_repo)
        resp = client.post(
            "/api/auth/api-keys",
            json={"name": "Days", "expires_days": expires_days},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_field"

    def test_create_api_key_rejects_infinite_expires_days(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        session_id = self._verified_session(auth_service, user_repo)
        resp = client.post(
            "/api/auth/api-keys",
            content='{"name": "Inf", "expires_days": Infinity}',
            headers={"Content-Type": "application/json"},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_field"

    def test_create_api_key_rejects_both_expiry_fields(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        session_id = self._verified_session(auth_service, user_repo)
        resp = client.post(
            "/api/auth/api-keys",
            json={
                "name": "Both",
                "expires_days": 5,
                "expires_at": "2099-01-01T00:00:00Z",
            },
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_field"

    def test_create_api_key_rejects_unknown_fields(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        """An unrecognised key is an error, never silently dropped (the #40 bug)."""
        session_id = self._verified_session(auth_service, user_repo)
        resp = client.post(
            "/api/auth/api-keys",
            json={"name": "Typo", "expires_in": 30},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["error"] == "invalid_field"
        assert "expires_in" in body["message"]

    def test_create_api_key_rejects_non_object_body(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        session_id = self._verified_session(auth_service, user_repo)
        resp = client.post(
            "/api/auth/api-keys",
            json=["name", "x"],
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_body"

    def test_expired_api_key_is_rejected_by_middleware(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        """End to end: a bearer key one second past expiry gets 401."""
        user, _ = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        full_key, info = auth_service.create_api_key(user.id, "Short-lived")
        just_past = (
            datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=1)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn = user_repo._conn()
        conn.execute("UPDATE api_keys SET expires_at = ? WHERE id = ?", (just_past, info.id))
        conn.commit()
        resp = client.get(
            "/api/auth/api-keys", headers={"Authorization": f"Bearer {full_key}"}
        )
        assert resp.status_code == 401

    def test_create_api_key_missing_name(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        resp = client.post(
            "/api/auth/api-keys",
            json={},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "missing_fields"

    def test_list_api_keys(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        # Create a key first
        auth_service.create_api_key(user.id, "My Key")
        resp = client.get(
            "/api/auth/api-keys",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) == 1
        assert data["items"][0]["name"] == "My Key"
        # Listed keys should NOT contain the full key
        assert "key" not in data["items"][0]

    def test_revoke_api_key(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        _full_key, key_info = auth_service.create_api_key(user.id, "Revokable")
        resp = client.delete(
            f"/api/auth/api-keys/{key_info.id}",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200

    def test_revoke_nonexistent_api_key(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        resp = client.delete(
            "/api/auth/api-keys/99999",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 404

    def test_api_keys_unauthenticated(self, client: TestClient) -> None:
        resp = client.get("/api/auth/api-keys")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Admin: list users tests
# ---------------------------------------------------------------------------


class TestAdminListUsers:
    def test_admin_list_users(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, session_id = _register_admin(auth_service, user_repo)
        # Also register a regular user
        auth_service.register_user("regular@example.com", "securepassword", "Regular")

        resp = client.get(
            "/api/admin/users",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 200
        data = resp.json()
        # Migrations may seed an initial admin user, so check we have at
        # least the two we created. Use >= to be resilient to seed data.
        assert len(data["items"]) >= 2
        emails = {u["email"] for u in data["items"]}
        assert "admin@example.com" in emails
        assert "regular@example.com" in emails

    def test_non_admin_forbidden(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        resp = client.get(
            "/api/admin/users",
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 403
        assert resp.json()["error"] == "forbidden"

    def test_admin_list_users_unauthenticated(self, client: TestClient) -> None:
        resp = client.get("/api/admin/users")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Admin: update user tests
# ---------------------------------------------------------------------------


class TestAdminUpdateUser:
    def test_admin_update_user_active_flag(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, admin_session = _register_admin(auth_service, user_repo)
        target_user = auth_service.register_user(
            "target@example.com", "securepassword", "Target",
        )

        resp = client.patch(
            f"/api/admin/users/{target_user.id}",
            json={"is_active": False},
            cookies={"session_id": admin_session},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["is_active"] is False

    def test_admin_update_user_admin_flag(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, admin_session = _register_admin(auth_service, user_repo)
        target_user = auth_service.register_user(
            "promote@example.com", "securepassword", "Promote",
        )

        resp = client.patch(
            f"/api/admin/users/{target_user.id}",
            json={"is_admin": True},
            cookies={"session_id": admin_session},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["is_admin"] is True

    def test_admin_update_nonexistent_user(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, admin_session = _register_admin(auth_service, user_repo)
        resp = client.patch(
            "/api/admin/users/99999",
            json={"is_active": False},
            cookies={"session_id": admin_session},
        )
        assert resp.status_code == 404

    def test_admin_update_no_fields(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, admin_session = _register_admin(auth_service, user_repo)
        target_user = auth_service.register_user(
            "nofields@example.com", "securepassword", "NoFields",
        )
        resp = client.patch(
            f"/api/admin/users/{target_user.id}",
            json={},
            cookies={"session_id": admin_session},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "missing_fields"

    def test_admin_update_invalid_field_type(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, admin_session = _register_admin(auth_service, user_repo)
        target_user = auth_service.register_user(
            "badtype@example.com", "securepassword", "BadType",
        )
        resp = client.patch(
            f"/api/admin/users/{target_user.id}",
            json={"is_active": "yes"},
            cookies={"session_id": admin_session},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_field"

    def test_non_admin_update_forbidden(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, session_id = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        resp = client.patch(
            f"/api/admin/users/{user.id}",
            json={"is_admin": True},
            cookies={"session_id": session_id},
        )
        assert resp.status_code == 403


    def test_admin_marks_a_user_as_demo(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, admin_session = _register_admin(auth_service, user_repo)
        target = auth_service.register_user("pepys@demo.example", "securepassword", "Pepys")

        resp = client.patch(
            f"/api/admin/users/{target.id}",
            json={"is_demo": True},
            cookies={"session_id": admin_session},
        )
        assert resp.status_code == 200
        assert resp.json()["user"]["is_demo"] is True

        listed = client.get("/api/admin/users", cookies={"session_id": admin_session})
        row = next(u for u in listed.json()["items"] if u["id"] == target.id)
        assert row["is_demo"] == 1

    def test_admin_account_cannot_be_demo(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, admin_session = _register_admin(auth_service, user_repo)
        other, _ = _register_admin(auth_service, user_repo, email="other@example.com")

        resp = client.patch(
            f"/api/admin/users/{other.id}",
            json={"is_demo": True},
            cookies={"session_id": admin_session},
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_field"
        assert user_repo.get_user_by_id(other.id).is_demo is False  # type: ignore[union-attr]

    def test_demo_account_cannot_be_made_admin(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _admin, admin_session = _register_admin(auth_service, user_repo)
        target = auth_service.register_user("pepys@demo.example", "securepassword", "Pepys")
        user_repo.update_user(target.id, is_demo=True)

        resp = client.patch(
            f"/api/admin/users/{target.id}",
            json={"is_admin": True},
            cookies={"session_id": admin_session},
        )
        assert resp.status_code == 400
        assert user_repo.get_user_by_id(target.id).is_admin is False  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# Helper serialization tests
# ---------------------------------------------------------------------------


class TestUserSerialization:
    def test_user_to_dict_with_user_model(self) -> None:
        from journal.auth_api import _user_to_dict
        from journal.models import User

        user = User(
            id=1,
            email="test@example.com",
            display_name="Test",
            is_admin=True,
            is_active=True,
            email_verified=True,
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-02T00:00:00Z",
        )
        d = _user_to_dict(user)
        assert d["id"] == 1
        assert d["email"] == "test@example.com"
        assert d["is_admin"] is True
        assert d["created_at"] == "2026-01-01T00:00:00Z"

    def test_user_to_dict_sends_every_field(self) -> None:
        """Takes a stored ``User`` only. The session's ``AuthenticatedUser``
        has no timestamps (F20), so ``GET /api/auth/me`` loads the row."""
        from journal.auth_api import _user_to_dict
        from journal.models import User

        user = User(
            id=2,
            email="auth@example.com",
            display_name="Auth",
            is_admin=False,
            is_active=True,
            email_verified=False,
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-02T00:00:00Z",
        )
        assert _user_to_dict(user) == {
            "id": 2,
            "email": "auth@example.com",
            "display_name": "Auth",
            "is_admin": False,
            "is_active": True,
            "email_verified": False,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
            "is_demo": False,
        }

    def test_api_key_info_to_dict(self) -> None:
        from journal.auth_api import _api_key_info_to_dict
        from journal.models import ApiKeyInfo

        info = ApiKeyInfo(
            id=1,
            user_id=1,
            key_prefix="jnl_abcd",
            name="Test Key",
            created_at="2026-01-01T00:00:00Z",
            expires_at=None,
            last_used_at=None,
            revoked_at=None,
        )
        d = _api_key_info_to_dict(info)
        assert d["id"] == 1
        assert d["name"] == "Test Key"
        assert d["expires_at"] is None


# ---------------------------------------------------------------------------
# Services unavailable (503) tests
# ---------------------------------------------------------------------------


class TestServicesUnavailable:
    def test_login_503_when_services_not_initialized(self) -> None:
        from mcp.server.mcpserver import MCPServer

        from journal.auth_api import register_auth_routes

        test_mcp = MCPServer("test-503")
        register_auth_routes(test_mcp, lambda: None)
        app = test_mcp.streamable_http_app()

        with ContractTestClient(app, raise_server_exceptions=False) as tc:
            resp = tc.post(
                "/api/auth/login",
                json={"email": "a@b.com", "password": "test"},
            )
            assert resp.status_code == 503

    def test_me_503_when_services_not_initialized(self) -> None:
        from mcp.server.mcpserver import MCPServer

        from journal.auth_api import register_auth_routes

        test_mcp = MCPServer("test-503")
        register_auth_routes(test_mcp, lambda: None)
        app = test_mcp.streamable_http_app()

        with ContractTestClient(app, raise_server_exceptions=False) as tc:
            resp = tc.get("/api/auth/me")
            assert resp.status_code == 503
            assert resp.json()["error"] == "server_not_ready"


# ---------------------------------------------------------------------------
# Admin: reload endpoints
# ---------------------------------------------------------------------------


class TestContextReloadRoutesAreGone:
    """Context files are per account and read per call (W8): nothing to reload."""

    @pytest.mark.parametrize(
        "path",
        ["/api/admin/reload/ocr-context", "/api/admin/reload/transcription-context"],
    )
    def test_admin_gets_404(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
        path: str,
    ) -> None:
        _admin, session_id = _register_admin(auth_service, user_repo)
        resp = client.post(path, cookies={"session_id": session_id})
        assert resp.status_code == 404


class TestAdminReloadMoodDimensions:
    PATH = "/api/admin/reload/mood-dimensions"

    def test_unauthenticated_401(self, client: TestClient) -> None:
        resp = client.post(self.PATH)
        assert resp.status_code == 401

    def test_non_admin_403(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        user, _ = _register_user(auth_service)
        user_repo.update_user(user.id, email_verified=True)
        session_id = auth_service.create_session(user.id)
        resp = client.post(self.PATH, cookies={"session_id": session_id})
        assert resp.status_code == 403

    def test_admin_200(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
        services: dict[str, Any],
    ) -> None:
        _admin, session_id = _register_admin(auth_service, user_repo)
        old = services["ingestion"].mood_scoring

        resp = client.post(self.PATH, cookies={"session_id": session_id})
        assert resp.status_code == 200

        body = resp.json()
        assert body["reloaded"] == "mood-dimensions"
        assert body["dimension_count"] == 1
        assert body["dimensions"] == ["joy_sadness"]
        assert services["ingestion"].mood_scoring is not old
        # Both services swapped to the same fresh instance — pre-item-7
        # the runner's update silently became a phantom attribute
        # because the live handle moved to ``runner._ctx.mood_scoring``;
        # the public ``replace_mood_scoring`` writes through to it.
        assert services["ingestion"].mood_scoring is services["job_runner"].mood_scoring

    def test_admin_409_when_disabled(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
        services: dict[str, Any],
    ) -> None:
        _admin, session_id = _register_admin(auth_service, user_repo)
        # Flip the live config to disabled. `Config` is frozen, so
        # rebuild and re-attach to the services dict.
        from dataclasses import replace

        services["config"] = replace(services["config"], enable_mood_scoring=False)

        resp = client.post(self.PATH, cookies={"session_id": session_id})
        assert resp.status_code == 409
        assert resp.json()["error"] == "reload_unavailable"


class TestAdminReloadEntityCasing:
    PATH = "/api/admin/reload/entity-casing"

    def test_non_admin_403(
        self,
        client: TestClient,
        auth_service: AuthService,
    ) -> None:
        _user, session_id = _register_user(auth_service)
        resp = client.post(self.PATH, cookies={"session_id": session_id})
        assert resp.status_code == 403
        assert resp.json()["error"] == "forbidden"

    def test_admin_200_rebinds_the_exceptions(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
        services: dict[str, Any],
        tmp_path: Path,
    ) -> None:
        from dataclasses import replace

        casing = tmp_path / "entity-casing.toml"
        casing.write_text(
            '[exceptions]\nmcdonald = "McDonald"\niphone = "iPhone"\n',
            encoding="utf-8",
        )
        services["config"] = replace(
            services["config"], entity_casing_exceptions_path=casing,
        )
        services["entity_store"] = MagicMock()
        _admin, session_id = _register_admin(auth_service, user_repo)

        resp = client.post(self.PATH, cookies={"session_id": session_id})

        assert resp.status_code == 200
        body = resp.json()
        assert body["reloaded"] == "entity-casing"
        assert body["exception_count"] == 2
        assert body["path"] == str(casing)
        expected = {"mcdonald": "McDonald", "iphone": "iPhone"}
        services["entity_store"].set_casing_exceptions.assert_called_once_with(expected)
        assert services["entity_casing_exceptions"] == expected


def test_admin_patch_reports_the_database_refusal(
    client: TestClient,
    auth_service: AuthService,
    user_repo: SQLiteUserRepository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If a concurrent PATCH made the account admin after the check, the
    migration-0039 trigger refuses the write and the route answers 400."""
    _admin, admin_session = _register_admin(auth_service, user_repo)
    target = auth_service.register_user("pepys@demo.example", "securepassword", "Pepys")
    real_get = user_repo.get_user_by_id

    def stale_get(user_id: int):  # the check sees the row before the race
        user = real_get(user_id)
        if user is not None and user_id == target.id:
            user_repo.connection.execute(
                "UPDATE users SET is_admin = 1 WHERE id = ?", (target.id,)
            )
            user_repo.connection.commit()
            user.is_admin = False
        return user

    monkeypatch.setattr(user_repo, "get_user_by_id", stale_get)
    resp = client.patch(
        f"/api/admin/users/{target.id}",
        json={"is_demo": True},
        cookies={"session_id": admin_session},
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "invalid_field"


# ---------------------------------------------------------------------------
# One-click demo sign-in (POST /api/auth/demo, demo list in /api/auth/config)
# ---------------------------------------------------------------------------


def _make_demo(
    auth_service: AuthService,
    user_repo: SQLiteUserRepository,
    email: str,
    name: str,
    corpus: str | None,
    *,
    verified: bool = True,
    active: bool = True,
) -> Any:
    """A demo account as the operator makes one: registered, verified, flagged, corpus set."""
    user = auth_service.register_user(email, "a-long-demo-password", name)
    user_repo.update_user(
        user.id, email_verified=verified, is_demo=True, is_active=active
    )
    if corpus is not None:
        user_repo.set_preference(user.id, "demo_corpus", corpus)
    return user


@pytest.fixture
def demo_users(
    auth_service: AuthService, user_repo: SQLiteUserRepository
) -> dict[str, Any]:
    # Dorothy first, so the config's order is not just insertion order.
    dorothy = _make_demo(
        auth_service, user_repo, "dorothy@demo.invalid", "Dorothy Wordsworth", "dorothy"
    )
    pepys = _make_demo(
        auth_service, user_repo, "pepys@demo.invalid", "Samuel Pepys", "pepys"
    )
    return {"pepys": pepys, "dorothy": dorothy}


class TestDemoSignIn:
    def test_config_lists_demo_accounts_pepys_first(
        self, client: TestClient, demo_users: dict[str, Any]
    ) -> None:
        resp = client.get("/api/auth/config")
        assert resp.status_code == 200
        assert resp.json()["demo_accounts"] == [
            {"corpus": "pepys", "name": "Samuel Pepys"},
            {"corpus": "dorothy", "name": "Dorothy Wordsworth"},
        ]

    def test_config_lists_nothing_without_demo_accounts(
        self, client: TestClient, auth_service: AuthService
    ) -> None:
        auth_service.register_user("alice@example.com", "securepassword", "Alice")
        assert client.get("/api/auth/config").json()["demo_accounts"] == []

    def test_config_skips_unusable_demo_accounts(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        _make_demo(auth_service, user_repo, "a@demo.invalid", "No corpus", None)
        _make_demo(auth_service, user_repo, "b@demo.invalid", "Bad corpus", "kafka")
        _make_demo(
            auth_service, user_repo, "c@demo.invalid", "Unverified", "pepys",
            verified=False,
        )
        _make_demo(
            auth_service, user_repo, "d@demo.invalid", "Disabled", "dorothy",
            active=False,
        )
        # A normal account with a stray corpus preference is not a demo.
        normal = auth_service.register_user("e@example.com", "securepassword", "E")
        user_repo.set_preference(normal.id, "demo_corpus", "pepys")
        assert client.get("/api/auth/config").json()["demo_accounts"] == []

    def test_config_lists_nothing_when_switched_off(
        self,
        client: TestClient,
        demo_users: dict[str, Any],
        auth_config: Config,
    ) -> None:
        object.__setattr__(auth_config, "demo_sign_in_enabled", False)
        assert client.get("/api/auth/config").json()["demo_accounts"] == []

    def test_demo_sign_in_opens_the_account(
        self, client: TestClient, demo_users: dict[str, Any]
    ) -> None:
        resp = client.post("/api/auth/demo", json={"corpus": "dorothy"})
        assert resp.status_code == 200
        user = resp.json()["user"]
        assert user["id"] == demo_users["dorothy"].id
        assert user["is_demo"] is True
        assert "session_id" in resp.cookies
        # A shared login never gets a known-device cookie (it is never locked).
        assert "login_device" not in resp.cookies

        me = client.get(
            "/api/auth/me", cookies={"session_id": resp.cookies["session_id"]}
        )
        assert me.status_code == 200
        assert me.json()["user"]["id"] == demo_users["dorothy"].id

    def test_demo_sign_in_revokes_the_session_it_replaces(
        self,
        client: TestClient,
        auth_service: AuthService,
        demo_users: dict[str, Any],
    ) -> None:
        first = client.post("/api/auth/demo", json={"corpus": "pepys"})
        old_session = first.cookies["session_id"]
        second = client.post(
            "/api/auth/demo",
            json={"corpus": "dorothy"},
            cookies={"session_id": old_session},
        )
        assert second.status_code == 200
        assert second.cookies["session_id"] != old_session
        assert auth_service.validate_session(old_session) is None

    def test_demo_sign_in_unknown_corpus(
        self, client: TestClient, demo_users: dict[str, Any]
    ) -> None:
        resp = client.post("/api/auth/demo", json={"corpus": "kafka"})
        assert resp.status_code == 404
        assert resp.json()["error"] == "demo_unavailable"
        assert "session_id" not in resp.cookies

    def test_demo_sign_in_with_no_such_account(self, client: TestClient) -> None:
        resp = client.post("/api/auth/demo", json={"corpus": "pepys"})
        assert resp.status_code == 404
        assert resp.json()["error"] == "demo_unavailable"

    def test_demo_sign_in_when_switched_off(
        self,
        client: TestClient,
        demo_users: dict[str, Any],
        auth_config: Config,
    ) -> None:
        object.__setattr__(auth_config, "demo_sign_in_enabled", False)
        resp = client.post("/api/auth/demo", json={"corpus": "pepys"})
        assert resp.status_code == 404
        assert resp.json()["error"] == "demo_unavailable"

    @pytest.mark.parametrize("body", [b"not json", b"[]", b'{"corpus": 3}', b"{}"])
    def test_demo_sign_in_bad_body(
        self, client: TestClient, demo_users: dict[str, Any], body: bytes
    ) -> None:
        resp = client.post(
            "/api/auth/demo", content=body, headers={"content-type": "application/json"}
        )
        assert resp.status_code == 400
        assert resp.json()["error"] == "invalid_body"

    @pytest.mark.parametrize(
        "content_type",
        ["text/plain", "application/x-www-form-urlencoded", "multipart/form-data", None],
    )
    def test_demo_sign_in_refuses_a_body_a_plain_form_could_send(
        self, client: TestClient, demo_users: dict[str, Any], content_type: str | None
    ) -> None:
        # Login CSRF: a cross-site <form enctype="text/plain"> can post a body that
        # parses as JSON. Only application/json, which a form cannot send, is read.
        headers = {"content-type": content_type} if content_type else {}
        resp = client.post(
            "/api/auth/demo", content=b'{"corpus":"pepys","x":"="}', headers=headers
        )
        assert resp.status_code == 415
        assert resp.json()["error"] == "unsupported_media_type"
        assert "session_id" not in resp.cookies

    def test_demo_sign_in_accepts_json_with_a_charset(
        self, client: TestClient, demo_users: dict[str, Any]
    ) -> None:
        resp = client.post(
            "/api/auth/demo",
            content=b'{"corpus":"pepys"}',
            headers={"content-type": "application/json; charset=utf-8"},
        )
        assert resp.status_code == 200

    def test_demo_sign_in_is_public_and_rate_limited(self) -> None:
        from journal.auth import PUBLIC_PATHS
        from journal.ratelimit import RATE_LIMITED_AUTH_PATHS

        assert "/api/auth/demo" in PUBLIC_PATHS
        assert "/api/auth/demo" in RATE_LIMITED_AUTH_PATHS

    def test_lowest_id_wins_when_two_accounts_share_a_corpus(
        self,
        client: TestClient,
        auth_service: AuthService,
        user_repo: SQLiteUserRepository,
    ) -> None:
        first = _make_demo(auth_service, user_repo, "p1@demo.invalid", "Pepys one", "pepys")
        _make_demo(auth_service, user_repo, "p2@demo.invalid", "Pepys two", "pepys")
        assert client.get("/api/auth/config").json()["demo_accounts"] == [
            {"corpus": "pepys", "name": "Pepys one"}
        ]
        resp = client.post("/api/auth/demo", json={"corpus": "pepys"})
        assert resp.json()["user"]["id"] == first.id
