"""What a shared demo account may and may not do (W4, W21).

A demo account (``users.is_demo = 1``) is one login shared by anyone who has
the password, and the demo is open to the public. Visitors may read the whole
journal, and search it, but may not change anything or make the server pay a
model provider (W21). ``RequireAuthMiddleware`` answers 403 ``demo_locked``
to:

- every POST, PUT, PATCH and DELETE except the two in
  :data:`DEMO_ALLOWED_WRITES` (logging out, and the appearance preferences,
  which the handler narrows to :data:`DEMO_PREFERENCE_KEYS`);
- the reads in :data:`DEMO_DENY_RULES`: personal fitness connections, admin
  and ``/mcp``.

Writes are denied by default, so a new write route is closed to demo
accounts until someone allows it here. ``tests/test_demo_free.py`` calls every
route as a demo account and fails on any that reaches a paid provider, except
``GET /api/search``, which keeps full hybrid search (owner, 2026-12-02).
"""

from __future__ import annotations

from dataclasses import dataclass

#: Error body for a locked route. The webapp shows the same words.
DEMO_LOCKED_BODY: dict[str, str] = {
    "error": "demo_locked",
    "message": "Locked in the demo account.",
}

MUTATING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class DemoDenyRule:
    """Deny ``methods`` (``None`` for every method) on ``prefix`` and below it."""

    prefix: str
    methods: frozenset[str] | None
    why: str

    def matches(self, method: str, path: str) -> bool:
        if self.methods is not None and method not in self.methods:
            return False
        return path == self.prefix or path.startswith(self.prefix.rstrip("/") + "/")


DEMO_DENY_RULES: tuple[DemoDenyRule, ...] = (
    DemoDenyRule("/api/auth/api-keys", MUTATING_METHODS, "API keys outlive the visit"),
    DemoDenyRule("/api/auth/me", frozenset({"PATCH"}), "the display name is shared"),
    DemoDenyRule(
        "/api/auth/resend-verification", MUTATING_METHODS, "sends mail to the account"
    ),
    DemoDenyRule("/api/notifications", MUTATING_METHODS, "pushes to someone's phone"),
    DemoDenyRule("/api/fitness/garmin", None, "a personal Garmin login"),
    DemoDenyRule("/api/fitness/strava", None, "a personal Strava login"),
    DemoDenyRule("/api/fitness/sync", MUTATING_METHODS, "uses a fitness connection"),
    DemoDenyRule("/api/fitness/backfill", MUTATING_METHODS, "uses a fitness connection"),
    DemoDenyRule("/api/admin", None, "a demo account is never an admin"),
    DemoDenyRule("/api/settings", MUTATING_METHODS, "server settings"),
    DemoDenyRule(
        "/api/users/me/context-files",
        MUTATING_METHODS,
        "the account's OCR and transcription glossary, shared by every visitor",
    ),
    DemoDenyRule("/mcp", None, "MCP clients use API keys, which demo accounts lack"),
)

#: The only writes a demo visitor may make, as ``(method, path)``. Every other
#: POST, PUT, PATCH and DELETE is refused (W21).
DEMO_ALLOWED_WRITES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/api/auth/logout"),
        ("PATCH", "/api/users/me/preferences"),  # appearance keys only, checked in the handler
    }
)

#: The same two routes by name, as in ``@mcp.custom_route(..., name=...)``.
DEMO_ALLOWED_MUTATIONS: frozenset[str] = frozenset(
    {
        "api_auth_logout",
        "api_preferences_patch",
    }
)

#: Preferences a demo visitor may set: the accent colour and layouts.
DEMO_PREFERENCE_KEYS: frozenset[str] = frozenset(
    {
        "accent",
        "dashboard_layout",
        "fitness_layout",
        "entry_list_columns",
        "job_list_columns",
    }
)

#: Preferences never shown to a demo visitor, in case one was set before the
#: account became a demo account.
DEMO_HIDDEN_PREFERENCE_KEYS: frozenset[str] = frozenset(
    {"pushover_user_key", "pushover_app_token"}
)

def is_demo_denied(method: str, path: str) -> bool:
    """True when a demo account may not call ``method path``."""
    if method in MUTATING_METHODS and (method, path) not in DEMO_ALLOWED_WRITES:
        return True
    return any(rule.matches(method, path) for rule in DEMO_DENY_RULES)
