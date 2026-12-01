"""What a shared demo account may and may not do (W4).

A demo account (``users.is_demo = 1``) is one login shared by many visitors.
They may read and change the journal itself (entries, entities, chats,
storylines) because the account resets every night. They may not change
anything that belongs to the account rather than the journal: API keys, the
display name, notifications, fitness connections and preferences other than
appearance. ``RequireAuthMiddleware`` answers those requests with 403
``demo_locked``.

Every mutating route must be classified here, either by a deny rule or by
name in :data:`DEMO_ALLOWED_MUTATIONS`. ``tests/test_demo_lock.py`` fails on a
new POST, PUT, PATCH or DELETE route that is in neither.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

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

#: Mutating routes a demo visitor may call: they change only the journal's
#: own content, which the nightly reset restores. Route names, as in
#: ``@mcp.custom_route(..., name=...)``.
DEMO_ALLOWED_MUTATIONS: frozenset[str] = frozenset(
    {
        "api_auth_logout",
        "api_preferences_patch",  # appearance keys only, checked in the handler
        "api_entry_detail",
        "api_verify_doubts",
        "api_ingest_audio",
        "api_ingest_file",
        "api_ingest_images",
        "api_ingest_text",
        "api_conversations_create",
        "api_conversations_reply",
        "api_conversations_delete",
        "api_search_answer",
        "api_mood_backfill",
        "api_entities_extract",
        "api_update_entity",
        "api_delete_entity",
        "api_add_entity_alias",
        "api_delete_entity_alias",
        "api_quarantine_entity",
        "api_release_quarantine_entity",
        "api_merge_entities",
        "api_resolve_merge_candidate",
        "api_delete_pair_decision",
        "api_create_storyline",
        "api_update_storyline",
        "api_delete_storyline",
        "api_set_storyline_anchors",
        "api_refresh_storyline",
        "api_rename_storyline_chapter",
        "api_read_storyline_chapter",
        "api_unread_storyline_chapter",
        "api_unpublish_storyline_chapter",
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

#: Public routes (no session at all), so the demo flag never applies.
_PUBLIC_MUTATIONS: frozenset[str] = frozenset(
    {
        "api_auth_login",
        "api_auth_register",
        "api_auth_forgot_password",
        "api_auth_reset_password",
    }
)


def is_demo_denied(method: str, path: str) -> bool:
    """True when a demo account may not call ``method path``."""
    return any(rule.matches(method, path) for rule in DEMO_DENY_RULES)


def unclassified_routes(routes: Iterable[tuple[str, str, str]]) -> list[str]:
    """Names of mutating routes with no demo decision.

    ``routes`` holds ``(name, method, concrete path)`` triples. A mutating
    route is classified when a deny rule matches it, its name is in
    :data:`DEMO_ALLOWED_MUTATIONS`, or it is public.
    """
    missing: set[str] = set()
    for name, method, path in routes:
        if method not in MUTATING_METHODS:
            continue
        if name in DEMO_ALLOWED_MUTATIONS or name in _PUBLIC_MUTATIONS:
            continue
        if is_demo_denied(method, path):
            continue
        missing.add(name)
    return sorted(missing)
