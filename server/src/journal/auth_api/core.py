"""Core auth routes: session lifecycle + current-user reads + public auth-config flag.

Five routes:

- ``POST /api/auth/login`` — authenticate, issue session cookie.
- ``POST /api/auth/demo`` — open a demo account by its diary, no password
  ("Try the demo" on the sign-in page).
- ``POST /api/auth/logout`` — clear the session cookie and revoke server-side state.
- ``GET  /api/auth/me`` — return the currently authenticated user.
- ``GET  /api/auth/config`` — return the public registration-enabled flag and the
  demo accounts the sign-in page offers (no auth required).

Profile mutations (``PATCH /api/auth/me``) live in ``profile.py``; account
lifecycle (register / verify / reset) lives in ``account.py``. The auth-config
flag is here rather than in account.py because it's a session/auth
infrastructure read — even though it's anonymous and the registration toggle
is read before ``/register`` is called.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from starlette.responses import JSONResponse

from journal.api import _runtime_get
from journal.auth import clear_session_cookie, get_authenticated_user, set_session_cookie
from journal.auth_api._shared import _services_or_503, _user_to_dict
from journal.services.auth import LOGIN_DEVICE_COOKIE, LOGIN_DEVICE_MAX_AGE_S
from journal.services.demo.sign_in import demo_account_for, demo_accounts

if TYPE_CHECKING:
    from collections.abc import Callable

    from mcp.server.mcpserver import MCPServer
    from starlette.requests import Request

    from journal.api.contract import schemas as contract
    from journal.db.user_repository import SQLiteUserRepository
    from journal.services.auth import AuthService

log = logging.getLogger(__name__)


def register_core_routes(
    mcp: MCPServer,
    services_getter: Callable[[], dict | None],
) -> None:
    """Register session + current-user + auth-config routes on the MCP server."""

    # ── POST /api/auth/login ───────────────────────────────────────────

    @mcp.custom_route("/api/auth/login", methods=["POST"], name="api_auth_login")
    async def auth_login(request: Request) -> JSONResponse:
        """Authenticate with email + password, return user JSON + session cookie."""
        result = _services_or_503(services_getter)
        if isinstance(result, JSONResponse):
            return result
        services = result

        auth_service: AuthService = services["auth_service"]

        try:
            body = await request.json()
        except (json.JSONDecodeError, ValueError):
            return JSONResponse(
                {"error": "invalid_body", "message": "Invalid JSON body"},
                status_code=400,
            )

        email = body.get("email", "").strip()
        password = body.get("password", "")

        if not email or not password:
            return JSONResponse(
                {"error": "missing_fields", "message": "Email and password are required"},
                status_code=400,
            )

        try:
            user = auth_service.authenticate(
                email, password, device_token=request.cookies.get(LOGIN_DEVICE_COOKIE)
            )
        except ValueError as exc:
            log.info("Login failed for %s: %s", email, exc)
            return JSONResponse(
                {"error": "invalid_credentials", "message": str(exc)},
                status_code=401,
            )

        session_id = auth_service.create_session(
            user.id,
            user_agent=request.headers.get("user-agent"),
            ip_address=request.client.host if request.client else None,
        )

        response = JSONResponse({"user": _user_to_dict(user)})
        set_session_cookie(response, session_id)
        if not user.is_demo:
            # Mark this browser as a known device of the account, so failures
            # from other clients can never lock it out (W23). Sent back only to
            # this route. A shared demo login gets none: it is never locked.
            response.set_cookie(
                key=LOGIN_DEVICE_COOKIE,
                value=auth_service.issue_device_token(user.id),
                max_age=LOGIN_DEVICE_MAX_AGE_S,
                httponly=True,
                secure=True,
                samesite="strict",
                path="/api/auth/login",
            )
        log.info("Login succeeded for user %d (%s)", user.id, user.email)
        return response

    # ── POST /api/auth/demo ────────────────────────────────────────────

    @mcp.custom_route("/api/auth/demo", methods=["POST"], name="api_auth_demo")
    async def auth_demo(request: Request) -> JSONResponse:
        """Sign in to a demo account by its diary, with no password.

        Body ``{"corpus": "pepys"}``. The account is read-only and shared,
        so its password protects nothing a visitor could not see anyway
        (``docs/demo-accounts.md`` §5). Rate-limited per IP like login, and
        off when the ``demo_sign_in_enabled`` runtime setting is.
        """
        result = _services_or_503(services_getter)
        if isinstance(result, JSONResponse):
            return result
        services = result
        auth_service: AuthService = services["auth_service"]
        user_repo: SQLiteUserRepository = services["user_repo"]

        # Login CSRF: this route needs no credentials, so a cross-site
        # <form enctype="text/plain"> could otherwise post a body that parses
        # as JSON and swap the visitor's session for a demo one. A plain form
        # cannot send application/json, and a cross-site fetch that does
        # needs a CORS preflight first.
        content_type = request.headers.get("content-type", "")
        if content_type.split(";")[0].strip().lower() != "application/json":
            return JSONResponse(
                {
                    "error": "unsupported_media_type",
                    "message": "Send the body as application/json",
                },
                status_code=415,
            )

        try:
            body = await request.json()
        except (json.JSONDecodeError, ValueError):
            body = None
        corpus = body.get("corpus") if isinstance(body, dict) else None
        if not isinstance(corpus, str) or not corpus:
            return JSONResponse(
                {"error": "invalid_body", "message": "Name a demo diary in \"corpus\""},
                status_code=400,
            )

        user = (
            demo_account_for(user_repo, corpus)
            if _runtime_get(services, "demo_sign_in_enabled")
            else None
        )
        if user is None:
            return JSONResponse(
                {"error": "demo_unavailable", "message": "That demo isn't available."},
                status_code=404,
            )

        # Replace, don't stack: a browser switching diaries leaves no live
        # session behind.
        old_session = request.cookies.get("session_id")
        if old_session:
            auth_service.logout(old_session)

        session_id = auth_service.create_session(
            user.id,
            user_agent=request.headers.get("user-agent"),
            ip_address=request.client.host if request.client else None,
        )
        body_out: contract.AuthUserResponse = {"user": _user_to_dict(user)}
        response = JSONResponse(body_out)
        set_session_cookie(response, session_id)
        log.info("Demo sign-in to user %d (%s)", user.id, corpus)
        return response

    # ── POST /api/auth/logout ──────────────────────────────────────────

    @mcp.custom_route("/api/auth/logout", methods=["POST"], name="api_auth_logout")
    async def auth_logout(request: Request) -> JSONResponse:
        """Log out the current session."""
        result = _services_or_503(services_getter)
        if isinstance(result, JSONResponse):
            return result
        services = result

        auth_service: AuthService = services["auth_service"]
        session_id = request.cookies.get("session_id")

        if session_id:
            auth_service.logout(session_id)

        response = JSONResponse({"ok": True})
        clear_session_cookie(response)
        return response

    # ── GET /api/auth/me ───────────────────────────────────────────────

    @mcp.custom_route("/api/auth/me", methods=["GET"], name="api_auth_me")
    async def auth_me(request: Request) -> JSONResponse:
        """Return the currently authenticated user.

        Serializes the stored ``User`` row rather than the session's
        ``AuthenticatedUser``, which carries no ``created_at``/``updated_at``
        (it gave empty strings for both, F20). Same body as login, register
        and ``PATCH /api/auth/me``.
        """
        result = _services_or_503(services_getter)
        if isinstance(result, JSONResponse):
            return result
        user_repo: SQLiteUserRepository = result["user_repo"]

        user = get_authenticated_user(request)
        stored = user_repo.get_user_by_id(user.user_id)
        if stored is None:
            # The row went away after the middleware validated the session.
            return JSONResponse(
                {"error": "not_found", "message": "User not found"},
                status_code=404,
            )
        body: contract.AuthUserResponse = {"user": _user_to_dict(stored)}
        return JSONResponse(body)

    # ── GET /api/auth/config ───────────────────────────────────────────

    @mcp.custom_route("/api/auth/config", methods=["GET"], name="api_auth_config")
    async def auth_config(request: Request) -> JSONResponse:
        """Return public auth configuration (no auth required)."""
        result = _services_or_503(services_getter)
        if isinstance(result, JSONResponse):
            return result
        services = result

        reg = _runtime_get(services, "registration_enabled")
        demos: list[contract.DemoAccountOption] = []
        if _runtime_get(services, "demo_sign_in_enabled"):
            demos = [
                {"corpus": a.corpus, "name": a.user.display_name}
                for a in demo_accounts(services["user_repo"])
            ]
        body: contract.AuthConfigResponse = {
            "registration_enabled": bool(reg),
            "demo_accounts": demos,
        }
        return JSONResponse(body)
