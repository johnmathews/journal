"""Authentication middleware supporting cookie sessions and API key bearer tokens.

Two auth mechanisms, checked in order:
1. Cookie ``session_id`` -- used by the webapp (httpOnly, Secure, SameSite=Lax)
2. Header ``Authorization: Bearer <key>`` -- used by MCP and API clients

``McpSessionOwnerMiddleware`` then ties each MCP session (``mcp-session-id``)
to the user who opened it.

``build_auth_middleware_stack`` installs the stack, from
``mcp_server/runserver.py``, and it covers every route. Public paths (login,
register, health) are exempt.
"""

from __future__ import annotations

import contextvars
import logging
from collections import OrderedDict
from typing import TYPE_CHECKING

from starlette.authentication import (
    AuthCredentials,
    AuthenticationBackend,
    AuthenticationError,
)
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.responses import JSONResponse

from journal.demo_policy import DEMO_LOCKED_BODY, is_demo_denied
from journal.llm_user import llm_user_scope
from journal.ratelimit import (
    AuthRateLimitMiddleware,
    FixedWindowRateLimiter,
    TrustedProxies,
)
from journal.services.demo.gate import (
    DEMO_REFRESHING_BODY,
    OPEN_WHILE_REFRESHING,
    RETRY_AFTER_SECONDS,
)

if TYPE_CHECKING:
    from starlette.requests import HTTPConnection, Request
    from starlette.responses import Response
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from journal.services.auth import AuthService
    from journal.services.demo.gate import DemoRefreshGate

log = logging.getLogger(__name__)

# ContextVar holding the authenticated user_id for the current request.
# Set by RequireAuthMiddleware after successful auth, read by MCP tool
# helpers via get_current_user_id(). Defaults to None (unauthenticated).
_current_user_id: contextvars.ContextVar[int | None] = contextvars.ContextVar(
    "_current_user_id", default=None
)

# ---------------------------------------------------------------------------
# Exempt path sets
# ---------------------------------------------------------------------------

#: Paths that require no authentication at all.
PUBLIC_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/api/auth/login",
        "/api/auth/demo",
        "/api/auth/register",
        "/api/auth/config",
        "/api/auth/forgot-password",
        "/api/auth/verify-reset-token",
        "/api/auth/reset-password",
        "/api/auth/verify-email",
    }
)

#: Paths accessible by authenticated users who have NOT yet verified their
#: email. Everything else requires ``email_verified=True``.
VERIFICATION_EXEMPT_PATHS: frozenset[str] = frozenset(
    {
        "/api/auth/me",
        "/api/auth/logout",
        "/api/auth/resend-verification",
    }
)


# ---------------------------------------------------------------------------
# User identity object
# ---------------------------------------------------------------------------


class AuthenticatedUser:
    """User identity attached to ``request.user`` by the auth middleware.

    This class intentionally does **not** inherit from Starlette's
    :class:`~starlette.authentication.BaseUser` because ``BaseUser``
    defines ``display_name`` as a ``@property``, which conflicts with
    storing a user-supplied display name as a regular attribute (or
    constructor parameter of the same name).  Starlette's
    :class:`~starlette.middleware.authentication.AuthenticationMiddleware`
    only checks for ``is_authenticated``; it does not require ``BaseUser``
    inheritance.
    """

    def __init__(
        self,
        user_id: int,
        email: str,
        display_name: str,
        is_admin: bool,
        is_active: bool,
        email_verified: bool,
        is_demo: bool = False,
    ) -> None:
        self.user_id = user_id
        self.email = email
        self.display_name = display_name
        self.is_admin = is_admin
        self.is_active = is_active
        self.email_verified = email_verified
        self.is_demo = is_demo

    @property
    def is_authenticated(self) -> bool:
        return True

    @property
    def identity(self) -> str:
        return str(self.user_id)


# ---------------------------------------------------------------------------
# Authentication backend (populates request.user)
# ---------------------------------------------------------------------------


class SessionOrKeyBackend(AuthenticationBackend):
    """Try cookie session first, then bearer token API key."""

    def __init__(self, auth_service: AuthService) -> None:
        self._auth = auth_service

    async def authenticate(
        self, conn: HTTPConnection
    ) -> tuple[AuthCredentials, AuthenticatedUser] | None:
        # 1. Try cookie session
        session_id = conn.cookies.get("session_id")
        if session_id:
            user = self._auth.validate_session(session_id)
            if user:
                return self._make_result(user)

        # 2. Try bearer token (API key)
        auth_header = conn.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            key = auth_header.removeprefix("Bearer ").strip()
            if key:
                user = self._auth.validate_api_key(key)
                if user:
                    return self._make_result(user)

        # No valid auth found -- return None (unauthenticated)
        return None

    @staticmethod
    def _make_result(
        user: object,
    ) -> tuple[AuthCredentials, AuthenticatedUser]:
        """Build the ``(AuthCredentials, AuthenticatedUser)`` pair from a
        user record returned by the auth service.

        The *user* object is duck-typed -- it must expose ``id``, ``email``,
        ``display_name``, ``is_admin``, ``is_active``, and
        ``email_verified`` attributes, and may expose ``is_demo``.
        """
        scopes: list[str] = ["authenticated"]
        if getattr(user, "is_admin", False):
            scopes.append("admin")
        return AuthCredentials(scopes), AuthenticatedUser(
            user_id=user.id,  # type: ignore[attr-defined]
            email=user.email,  # type: ignore[attr-defined]
            display_name=user.display_name,  # type: ignore[attr-defined]
            is_admin=user.is_admin,  # type: ignore[attr-defined]
            is_active=user.is_active,  # type: ignore[attr-defined]
            email_verified=user.email_verified,  # type: ignore[attr-defined]
            is_demo=bool(getattr(user, "is_demo", False)),
        )


# ---------------------------------------------------------------------------
# Auth enforcement middleware (ASGI, wraps AuthenticationMiddleware)
# ---------------------------------------------------------------------------


def _on_auth_error(
    conn: HTTPConnection, exc: AuthenticationError
) -> JSONResponse:
    """Return a 401 JSON body when the backend raises
    :class:`AuthenticationError`."""
    return JSONResponse(
        {"error": "unauthorized", "message": str(exc)},
        status_code=401,
    )


class RequireAuthMiddleware:
    """Pure-ASGI middleware that enforces authentication on non-public paths.

    Must be applied as the **inner** layer, wrapped by Starlette's
    :class:`AuthenticationMiddleware`, so that ``scope["user"]`` is already
    populated when this middleware inspects it.

    Request flow::

        client -> CORS -> AuthenticationMiddleware -> RequireAuth -> route

    Enforcement rules (checked in order):

    1. OPTIONS requests always pass (CORS preflight).
    2. Paths in :data:`PUBLIC_PATHS` always pass.
    3. Unauthenticated requests receive a **401**.
    4. Authenticated but **inactive** users receive a **403**.
    5. Authenticated but **email-unverified** users receive a **403**
       unless the path is in :data:`VERIFICATION_EXEMPT_PATHS`.
    6. **Demo** users receive a **403** ``demo_locked`` on every write but
       logout and the appearance preferences, and on the reads denied in
       :mod:`journal.demo_policy` (W21). This comes before the refresh gate:
       a refused write is refused for good, not "try again in a minute".
    7. **Demo** users whose account is refreshing (``refresh_gate``, the
       nightly maintenance window) receive a **503** ``demo_refreshing`` on
       every route except ``GET /api/auth/me`` and ``POST /api/auth/logout``.
    8. Everything else passes through.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        exempt_paths: frozenset[str] = PUBLIC_PATHS,
        verification_exempt_paths: frozenset[str] = VERIFICATION_EXEMPT_PATHS,
        refresh_gate: DemoRefreshGate | None = None,
    ) -> None:
        self.app = app
        self._exempt_paths = exempt_paths
        self._verification_exempt_paths = verification_exempt_paths
        self._refresh_gate = refresh_gate

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        path: str = scope["path"]
        method: str = scope.get("method", "")

        # 1. OPTIONS always pass (CORS preflight)
        if method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        # 2. Public paths pass without auth
        if path in self._exempt_paths:
            await self.app(scope, receive, send)
            return

        # At this point, scope["user"] has been set by the inner
        # AuthenticationMiddleware.  If it wasn't (e.g. middleware ordering
        # bug), we treat the request as unauthenticated.
        user = scope.get("user")

        # 3. Unauthenticated
        if user is None or not getattr(user, "is_authenticated", False):
            response = JSONResponse(
                {"error": "unauthorized", "message": "Authentication required"},
                status_code=401,
            )
            await response(scope, receive, send)
            return

        # 4. Account disabled
        if not getattr(user, "is_active", True):
            response = JSONResponse(
                {"error": "forbidden", "message": "Account is disabled"},
                status_code=403,
            )
            await response(scope, receive, send)
            return

        # 5. Email not verified (unless on an exempt path)
        if (
            not getattr(user, "email_verified", True)
            and path not in self._verification_exempt_paths
        ):
            response = JSONResponse(
                {
                    "error": "forbidden",
                    "message": "Please verify your email",
                },
                status_code=403,
            )
            await response(scope, receive, send)
            return

        # 6. Shared demo login on a route it may not use (every write but two)
        if getattr(user, "is_demo", False) and is_demo_denied(method, path):
            response = JSONResponse(DEMO_LOCKED_BODY, status_code=403)
            await response(scope, receive, send)
            return

        # 7. A demo account inside its nightly maintenance window: 503 on
        # every route but the two that keep the session alive. Requests let
        # through are counted, so the window can wait for them to finish.
        gate = self._refresh_gate
        gated_user: int | None = None
        if gate is not None and getattr(user, "is_demo", False):
            uid: int = user.user_id
            if (method, path) not in OPEN_WHILE_REFRESHING:
                if not gate.try_enter(uid):
                    response = JSONResponse(
                        DEMO_REFRESHING_BODY,
                        status_code=503,
                        headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
                    )
                    await response(scope, receive, send)
                    return
                gated_user = uid

        # 8. All checks passed — propagate user_id via contextvar so
        # MCP tool functions (which lack a Request object) can read it,
        # and attribute every Anthropic call the request makes to the user
        # (``journal.llm_user``: their id, or ``demo``).
        token = _current_user_id.set(getattr(user, "user_id", None))
        try:
            with llm_user_scope(
                getattr(user, "user_id", None),
                is_demo=bool(getattr(user, "is_demo", False)),
            ):
                await self.app(scope, receive, send)
        finally:
            _current_user_id.reset(token)
            if gated_user is not None and gate is not None:
                gate.leave(gated_user)


MCP_SESSION_HEADER = "mcp-session-id"

# Same body and status the MCP SDK sends for an unknown session, so a
# rejected request is indistinguishable from one for a session that never
# existed. INVALID_REQUEST is JSON-RPC's -32600.
_MCP_SESSION_NOT_FOUND = {
    "jsonrpc": "2.0",
    "id": "server-error",
    "error": {"code": -32600, "message": "Session not found"},
}


class McpSessionOwnerMiddleware:
    """Pure-ASGI middleware that ties each MCP session to the user who opened it.

    An MCP session (the ``mcp-session-id`` header) spans many HTTP requests.
    The SDK only binds a session to its creator when the request carries the
    SDK's own OAuth user type, which this server's auth does not use. Without
    this layer, a request authenticated as one user but carrying another
    user's session ID runs its tool calls inside that other user's session.

    Applied inside :class:`RequireAuthMiddleware`, so every request that
    reaches it is authenticated and ``scope["user"]`` has a ``user_id``.

    - A request to the MCP path **without** a session ID may open a session:
      the session ID the response carries is recorded against the user.
    - A request **with** a session ID passes only if that session was opened
      by the same user. Otherwise it gets the SDK's own 404 "Session not
      found", whether the session belongs to someone else or to nobody.
    - A successful ``DELETE`` forgets the session.

    The table is bounded (*max_sessions*, oldest dropped first). A client
    whose session was dropped gets a 404 and opens a new session, which the
    MCP spec requires clients to do. The table is per process, as the SDK's
    own session table is.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        mcp_path: str = "/mcp",
        max_sessions: int = 10_000,
    ) -> None:
        self.app = app
        self._mcp_path = mcp_path.rstrip("/")
        self._max_sessions = max_sessions
        self._owners: OrderedDict[str, int] = OrderedDict()

    def owner_of(self, session_id: str) -> int | None:
        """The user ID that opened *session_id*, or ``None`` if unknown."""
        return self._owners.get(session_id)

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        if (
            scope["type"] != "http"
            or scope["path"].rstrip("/") != self._mcp_path
            or scope.get("method") == "OPTIONS"
        ):
            await self.app(scope, receive, send)
            return

        user_id: int | None = getattr(scope.get("user"), "user_id", None)
        session_id = _header(scope, MCP_SESSION_HEADER)

        if session_id is None:
            await self._open(scope, receive, send, user_id)
            return

        if user_id is None or self._owners.get(session_id) != user_id:
            log.warning(
                "Rejected an MCP request for a session its user did not open"
            )
            response = JSONResponse(_MCP_SESSION_NOT_FOUND, status_code=404)
            await response(scope, receive, send)
            return

        self._owners.move_to_end(session_id)
        status = await _send_and_capture(self.app, scope, receive, send)
        if scope.get("method") == "DELETE" and status is not None and status < 300:
            self._owners.pop(session_id, None)

    async def _open(
        self, scope: Scope, receive: Receive, send: Send, user_id: int | None
    ) -> None:
        async def record_session(message: Message) -> None:
            if message["type"] == "http.response.start" and user_id is not None:
                new_id = _response_header(message, MCP_SESSION_HEADER)
                if new_id is not None:
                    self._owners[new_id] = user_id
                    self._owners.move_to_end(new_id)
                    while len(self._owners) > self._max_sessions:
                        self._owners.popitem(last=False)
            await send(message)

        await self.app(scope, receive, record_session)


def _header(scope: Scope, name: str) -> str | None:
    """The first value of request header *name* (lower case), or ``None``."""
    wanted = name.encode("latin-1")
    for key, value in scope.get("headers", []):
        if key.lower() == wanted:
            return value.decode("latin-1")
    return None


def _response_header(message: Message, name: str) -> str | None:
    """The first value of header *name* in an ``http.response.start``."""
    wanted = name.encode("latin-1")
    for key, value in message.get("headers", []):
        if key.lower() == wanted:
            return value.decode("latin-1")
    return None


async def _send_and_capture(
    app: ASGIApp, scope: Scope, receive: Receive, send: Send
) -> int | None:
    """Run *app* and return the HTTP status it answered with."""
    status: int | None = None

    async def watch(message: Message) -> None:
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        await send(message)

    await app(scope, receive, watch)
    return status


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def get_current_user_id() -> int:
    """Return the user_id for the current request (set by auth middleware).

    Raises :class:`RuntimeError` if called outside an authenticated request.
    Intended for MCP tool functions that receive a ``Context`` instead of a
    ``Request``.
    """
    uid = _current_user_id.get()
    if uid is None:
        raise RuntimeError("No authenticated user in current context")
    return uid


def get_authenticated_user(request: Request) -> AuthenticatedUser:
    """Extract the authenticated user from *request*.

    Raises :class:`RuntimeError` if the request does not carry an
    :class:`AuthenticatedUser` (i.e. the middleware is misconfigured or
    the route should have been exempt).
    """
    user = request.user
    if not isinstance(user, AuthenticatedUser):
        raise RuntimeError("No authenticated user on request")
    return user


def set_session_cookie(
    response: Response,
    session_id: str,
    max_age: int = 604800,
) -> Response:
    """Set the ``session_id`` cookie on *response*.

    Parameters
    ----------
    response:
        Any Starlette ``Response``.
    session_id:
        The opaque session identifier.
    max_age:
        Cookie lifetime in seconds.  Defaults to **7 days** (604 800 s).
    """
    response.set_cookie(
        key="session_id",
        value=session_id,
        max_age=max_age,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )
    return response


def clear_session_cookie(response: Response) -> Response:
    """Delete the ``session_id`` cookie from *response*."""
    response.delete_cookie(key="session_id", path="/")
    return response


def build_auth_middleware_stack(
    app: ASGIApp,
    auth_service: AuthService,
    *,
    exempt_paths: frozenset[str] = PUBLIC_PATHS,
    verification_exempt_paths: frozenset[str] = VERIFICATION_EXEMPT_PATHS,
    rate_limiter: FixedWindowRateLimiter | None = None,
    trusted_proxies: TrustedProxies | None = None,
    refresh_gate: DemoRefreshGate | None = None,
) -> ASGIApp:
    """Convenience factory that wires up the middleware layers in the
    correct order.

    Returns the outermost middleware, ready to be used as the ASGI app.

    Layer order (outer to inner)::

        [AuthRateLimitMiddleware ->] AuthenticationMiddleware
            -> RequireAuthMiddleware -> McpSessionOwnerMiddleware -> route

    ``AuthenticationMiddleware`` populates ``scope["user"]`` (either an
    :class:`AuthenticatedUser` or Starlette's ``UnauthenticatedUser``).
    ``RequireAuthMiddleware`` then reads ``scope["user"]`` and enforces
    access rules before the request reaches the route handler, and
    ``McpSessionOwnerMiddleware`` keeps each MCP session to the user who
    opened it.

    When *rate_limiter* is provided, :class:`AuthRateLimitMiddleware`
    wraps the whole stack so over-limit POSTs to the anonymous auth
    endpoints are rejected with 429 before any credential work. The
    default (``None``) applies no rate limiting — production passes a
    limiter from ``Config.auth_rate_limit_*`` in ``runserver.py``, and
    *trusted_proxies* from ``Config.trusted_proxy_cidrs`` (``None`` means the
    default, Docker's address range).
    """
    require_auth = RequireAuthMiddleware(
        McpSessionOwnerMiddleware(app),
        exempt_paths=exempt_paths,
        verification_exempt_paths=verification_exempt_paths,
        refresh_gate=refresh_gate,
    )
    backend = SessionOrKeyBackend(auth_service)
    stack: ASGIApp = AuthenticationMiddleware(
        require_auth,
        backend=backend,
        on_error=_on_auth_error,
    )
    if rate_limiter is not None:
        stack = AuthRateLimitMiddleware(
            stack, rate_limiter, trusted_proxies=trusted_proxies
        )
    return stack
