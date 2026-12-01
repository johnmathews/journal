"""Tests for per-IP rate limiting on the anonymous auth endpoints.

Covers `journal.ratelimit` (the fixed-window limiter + pure-ASGI
middleware) and its wiring into `build_auth_middleware_stack`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from starlette.responses import JSONResponse

from journal.ratelimit import (
    DEFAULT_TRUSTED_PROXY_CIDRS,
    RATE_LIMITED_AUTH_PATHS,
    AuthRateLimitMiddleware,
    FixedWindowRateLimiter,
    parse_trusted_proxies,
)
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from starlette.testclient import TestClient
    from starlette.types import Receive, Scope, Send


async def _ok_app(scope: Scope, receive: Receive, send: Send) -> None:
    """Trivial inner ASGI app: 200 for every HTTP request."""
    if scope["type"] == "lifespan":
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return
    response = JSONResponse({"ok": True})
    await response(scope, receive, send)


#: The nginx container's address on the compose network: inside the default
#: trusted range, so its X-Real-IP header counts.
_NGINX_PEER = ("172.18.0.3", 41000)
#: A LAN client reaching :8400 directly, as the owner's MCP clients do.
_LAN_PEER = ("192.168.2.50", 41000)


def _client(
    limiter: FixedWindowRateLimiter,
    peer: tuple[str, int] = _NGINX_PEER,
) -> TestClient:
    return ContractTestClient(
        AuthRateLimitMiddleware(_ok_app, limiter),
        raise_server_exceptions=False,
        client=peer,
    )


# ---------------------------------------------------------------------------
# Limiter unit tests
# ---------------------------------------------------------------------------


class TestFixedWindowRateLimiter:
    def test_allows_up_to_max_requests(self) -> None:
        limiter = FixedWindowRateLimiter(max_requests=3, window_seconds=60)
        for _ in range(3):
            assert limiter.allow("1.2.3.4", "/api/auth/login") is True
        assert limiter.allow("1.2.3.4", "/api/auth/login") is False

    def test_window_expiry_resets_the_budget(self) -> None:
        now = [1000.0]
        limiter = FixedWindowRateLimiter(
            max_requests=2, window_seconds=300, clock=lambda: now[0]
        )
        assert limiter.allow("ip", "/p") is True
        assert limiter.allow("ip", "/p") is True
        assert limiter.allow("ip", "/p") is False
        # Just inside the window — still denied.
        now[0] += 299.0
        assert limiter.allow("ip", "/p") is False
        # Past the window — old timestamps evicted, budget restored.
        now[0] += 2.0
        assert limiter.allow("ip", "/p") is True

    def test_keys_are_per_ip_and_per_path(self) -> None:
        limiter = FixedWindowRateLimiter(max_requests=1, window_seconds=60)
        assert limiter.allow("a", "/login") is True
        assert limiter.allow("a", "/login") is False
        # Different IP, same path — independent budget.
        assert limiter.allow("b", "/login") is True
        # Same IP, different path — independent budget.
        assert limiter.allow("a", "/register") is True

    def test_stale_buckets_are_pruned_on_insert(self) -> None:
        now = [0.0]
        limiter = FixedWindowRateLimiter(
            max_requests=5, window_seconds=10, clock=lambda: now[0]
        )
        for i in range(50):
            limiter.allow(f"ip-{i}", "/p")
        assert len(limiter._buckets) == 50
        # All 50 buckets are stale once the window has fully passed;
        # the next insert must sweep them.
        now[0] += 11.0
        limiter.allow("fresh-ip", "/p")
        assert len(limiter._buckets) == 1


# ---------------------------------------------------------------------------
# Middleware tests
# ---------------------------------------------------------------------------


class TestAuthRateLimitMiddleware:
    def test_under_limit_requests_pass(self) -> None:
        client = _client(FixedWindowRateLimiter(max_requests=10, window_seconds=300))
        for _ in range(10):
            resp = client.post("/api/auth/login", json={})
            assert resp.status_code == 200

    def test_over_limit_returns_429(self) -> None:
        client = _client(FixedWindowRateLimiter(max_requests=10, window_seconds=300))
        for _ in range(10):
            assert client.post("/api/auth/login", json={}).status_code == 200
        resp = client.post("/api/auth/login", json={})
        assert resp.status_code == 429
        body = resp.json()
        assert body["error"] == "rate_limited"
        assert body["message"] == "Too many attempts — try again later"

    def test_per_ip_independence_via_x_real_ip(self) -> None:
        client = _client(FixedWindowRateLimiter(max_requests=2, window_seconds=300))
        for _ in range(2):
            client.post("/api/auth/login", json={}, headers={"X-Real-IP": "10.0.0.1"})
        # First IP is now exhausted ...
        resp = client.post(
            "/api/auth/login", json={}, headers={"X-Real-IP": "10.0.0.1"}
        )
        assert resp.status_code == 429
        # ... but a different IP has its own budget.
        resp = client.post(
            "/api/auth/login", json={}, headers={"X-Real-IP": "10.0.0.2"}
        )
        assert resp.status_code == 200

    def test_x_real_ip_takes_precedence_over_client_host(self) -> None:
        """All TestClient requests share the same transport client host;
        a fresh X-Real-IP from the trusted proxy must escape a limit accrued
        without the header — proving the header keys the bucket when
        present."""
        client = _client(FixedWindowRateLimiter(max_requests=1, window_seconds=300))
        assert client.post("/api/auth/login", json={}).status_code == 200
        # client-host bucket exhausted.
        assert client.post("/api/auth/login", json={}).status_code == 429
        resp = client.post(
            "/api/auth/login", json={}, headers={"X-Real-IP": "203.0.113.7"}
        )
        assert resp.status_code == 200

    def test_spoofed_x_real_ip_from_an_untrusted_peer_is_ignored(self) -> None:
        """F5: a LAN client on :8400 must not pick its own bucket."""
        client = _client(
            FixedWindowRateLimiter(max_requests=1, window_seconds=300), peer=_LAN_PEER
        )
        assert (
            client.post("/api/auth/login", json={}, headers={"X-Real-IP": "10.0.0.1"})
        ).status_code == 200
        resp = client.post(
            "/api/auth/login", json={}, headers={"X-Real-IP": "10.0.0.2"}
        )
        assert resp.status_code == 429

    def test_untrusted_peer_is_keyed_on_its_own_address(self) -> None:
        limiter = FixedWindowRateLimiter(max_requests=1, window_seconds=300)
        lan = _client(limiter, peer=_LAN_PEER)
        other = _client(limiter, peer=("192.168.2.51", 41000))
        assert lan.post("/api/auth/login", json={}).status_code == 200
        assert lan.post("/api/auth/login", json={}).status_code == 429
        assert other.post("/api/auth/login", json={}).status_code == 200

    def test_malformed_x_real_ip_from_the_proxy_falls_back_to_the_peer(self) -> None:
        client = _client(FixedWindowRateLimiter(max_requests=1, window_seconds=300))
        assert client.post("/api/auth/login", json={}).status_code == 200
        resp = client.post(
            "/api/auth/login", json={}, headers={"X-Real-IP": "not-an-ip"}
        )
        assert resp.status_code == 429

    def test_ipv6_visitors_share_a_bucket_per_64(self) -> None:
        """A home IPv6 allocation is a /64; rotating within it must not reset the budget."""
        client = _client(FixedWindowRateLimiter(max_requests=1, window_seconds=300))
        first = {"X-Real-IP": "2001:db8:1:2::1"}
        rotated = {"X-Real-IP": "2001:db8:1:2:ffff:ffff:ffff:ffff"}
        other_net = {"X-Real-IP": "2001:db8:1:3::1"}
        assert client.post("/api/auth/login", json={}, headers=first).status_code == 200
        assert client.post("/api/auth/login", json={}, headers=rotated).status_code == 429
        assert client.post("/api/auth/login", json={}, headers=other_net).status_code == 200

    def test_ipv4_mapped_ipv6_is_the_same_visitor_as_ipv4(self) -> None:
        client = _client(FixedWindowRateLimiter(max_requests=1, window_seconds=300))
        v4 = {"X-Real-IP": "203.0.113.7"}
        mapped = {"X-Real-IP": "::ffff:203.0.113.7"}
        assert client.post("/api/auth/login", json={}, headers=v4).status_code == 200
        assert client.post("/api/auth/login", json={}, headers=mapped).status_code == 429

    def test_custom_trusted_proxies(self) -> None:
        limiter = FixedWindowRateLimiter(max_requests=1, window_seconds=300)
        app = AuthRateLimitMiddleware(
            _ok_app, limiter, trusted_proxies=parse_trusted_proxies("192.168.2.50/32")
        )
        client = ContractTestClient(app, raise_server_exceptions=False, client=_LAN_PEER)
        for ip in ("10.0.0.1", "10.0.0.2"):
            resp = client.post("/api/auth/login", json={}, headers={"X-Real-IP": ip})
            assert resp.status_code == 200

    def test_each_auth_path_has_its_own_budget(self) -> None:
        client = _client(FixedWindowRateLimiter(max_requests=1, window_seconds=300))
        assert client.post("/api/auth/login", json={}).status_code == 200
        assert client.post("/api/auth/login", json={}).status_code == 429
        for path in sorted(RATE_LIMITED_AUTH_PATHS - {"/api/auth/login"}):
            assert client.post(path, json={}).status_code == 200

    def test_non_auth_routes_are_never_limited(self) -> None:
        client = _client(FixedWindowRateLimiter(max_requests=1, window_seconds=300))
        for _ in range(5):
            assert client.post("/api/entries", json={}).status_code == 200
            assert client.get("/health").status_code == 200

    def test_get_requests_to_auth_paths_are_not_limited(self) -> None:
        """Only POST is limited — e.g. GET /api/auth/verify-reset-token
        style probes flow through other paths/methods."""
        client = _client(FixedWindowRateLimiter(max_requests=1, window_seconds=300))
        for _ in range(5):
            assert client.get("/api/auth/login").status_code == 200


# ---------------------------------------------------------------------------
# Wiring into build_auth_middleware_stack
# ---------------------------------------------------------------------------


class TestMiddlewareStackWiring:
    @pytest.fixture
    def auth_service(self) -> MagicMock:
        svc = MagicMock()
        svc.validate_session.return_value = None
        svc.validate_api_key.return_value = None
        return svc

    def test_stack_applies_rate_limiter_when_provided(
        self, auth_service: MagicMock
    ) -> None:
        from journal.auth import build_auth_middleware_stack

        limiter = FixedWindowRateLimiter(max_requests=2, window_seconds=300)
        app = build_auth_middleware_stack(
            _ok_app, auth_service, rate_limiter=limiter
        )
        with ContractTestClient(app, raise_server_exceptions=False) as tc:
            assert tc.post("/api/auth/login", json={}).status_code == 200
            assert tc.post("/api/auth/login", json={}).status_code == 200
            resp = tc.post("/api/auth/login", json={})
            assert resp.status_code == 429
            assert resp.json()["error"] == "rate_limited"

    def test_stack_passes_trusted_proxies_to_the_limiter(
        self, auth_service: MagicMock
    ) -> None:
        from journal.auth import build_auth_middleware_stack

        limiter = FixedWindowRateLimiter(max_requests=1, window_seconds=300)
        app = build_auth_middleware_stack(
            _ok_app,
            auth_service,
            rate_limiter=limiter,
            trusted_proxies=parse_trusted_proxies("192.168.2.50"),
        )
        with ContractTestClient(
            app, raise_server_exceptions=False, client=_LAN_PEER
        ) as tc:
            for ip in ("10.0.0.1", "10.0.0.2"):
                resp = tc.post("/api/auth/login", json={}, headers={"X-Real-IP": ip})
                assert resp.status_code == 200

    def test_stack_without_rate_limiter_is_unlimited(
        self, auth_service: MagicMock
    ) -> None:
        """Default behavior (no limiter) is unchanged — this is what the
        existing auth test fixtures rely on for rapid-fire calls."""
        from journal.auth import build_auth_middleware_stack

        app = build_auth_middleware_stack(_ok_app, auth_service)
        with ContractTestClient(app, raise_server_exceptions=False) as tc:
            for _ in range(25):
                assert tc.post("/api/auth/login", json={}).status_code == 200


# ---------------------------------------------------------------------------
# TRUSTED_PROXY_CIDRS parsing
# ---------------------------------------------------------------------------


class TestParseTrustedProxies:
    def test_default_is_the_docker_range_and_not_the_lan(self) -> None:
        import ipaddress

        nets = parse_trusted_proxies(DEFAULT_TRUSTED_PROXY_CIDRS)
        assert any(ipaddress.ip_address("172.18.0.3") in n for n in nets)
        assert not any(ipaddress.ip_address("192.168.2.50") in n for n in nets)

    def test_comma_and_space_separated(self) -> None:
        nets = parse_trusted_proxies("10.0.0.0/8, 127.0.0.1  ::1")
        assert [str(n) for n in nets] == ["10.0.0.0/8", "127.0.0.1/32", "::1/128"]

    def test_empty_trusts_nobody(self) -> None:
        assert parse_trusted_proxies("") == ()

    def test_bad_entry_raises(self) -> None:
        with pytest.raises(ValueError, match="TRUSTED_PROXY_CIDRS"):
            parse_trusted_proxies("10.0.0.0/8,nonsense")

    def test_config_reads_the_env_var(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from journal.config import Config

        monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "10.1.0.0/16")
        assert Config().trusted_proxy_cidrs == "10.1.0.0/16"
        monkeypatch.delenv("TRUSTED_PROXY_CIDRS")
        assert Config().trusted_proxy_cidrs == DEFAULT_TRUSTED_PROXY_CIDRS
