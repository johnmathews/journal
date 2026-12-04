"""Tests for the entity MCP tools that read an entity's relationships.

``journal_get_entity_relationships`` runs against a real
``SQLiteEntityStore`` here, so the tests pin both its output text and how
many SQL statements it issues (#43 F29: it used to look each related entity
up one at a time).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from journal.db.repository import SQLiteEntryRepository
from journal.entitystore.store import SQLiteEntityStore

if TYPE_CHECKING:
    from journal.db.factory import ConnectionFactory


@pytest.fixture
def patched_user_id(monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr(
        "journal.mcp_server.tools._ctx.get_current_user_id",
        lambda: 1,
    )
    return 1


def _make_ctx(**lifespan: Any) -> MagicMock:
    ctx = MagicMock()
    ctx.request_context.lifespan_context = dict(lifespan)
    return ctx


def _relationships(store: SQLiteEntityStore, entity_id: int) -> str:
    from journal.mcp_server import journal_get_entity_relationships

    return journal_get_entity_relationships(
        entity_id=entity_id, ctx=_make_ctx(entity_store=store),
    )


def _seed_hub(
    factory: ConnectionFactory, related: int,
) -> tuple[SQLiteEntityStore, int]:
    """Atlas knows ``related`` people; the last of them also mentors Atlas.

    Returns ``(store, atlas_id)``.
    """
    repo = SQLiteEntryRepository(factory)
    store = SQLiteEntityStore(factory)
    atlas = store.create_entity("person", f"Atlas{related}", "", "2026-03-22", user_id=1)
    for i in range(related):
        entry = repo.create_entry(f"2026-03-{i + 1:02d}", "photo", f"Entry {i}.", 2)
        friend = store.create_entity(
            "person", f"Friend{related}-{i}", "", "2026-03-22", user_id=1,
        )
        store.create_relationship(
            atlas.id, "knows", friend.id, "q", entry.id, 0.9 - i / 10, "run-1",
        )
        if i == related - 1:
            store.create_relationship(
                friend.id, "mentors", atlas.id, "q", entry.id, 0.5, "run-1",
            )
    return store, atlas.id


class TestGetEntityRelationshipsOutput:
    def test_lists_outgoing_and_incoming_edges(
        self, factory: ConnectionFactory, patched_user_id: int,
    ) -> None:
        repo = SQLiteEntryRepository(factory)
        store = SQLiteEntityStore(factory)
        entry = repo.create_entry("2026-03-22", "photo", "Atlas visited Vienna.", 3)
        later = repo.create_entry("2026-03-23", "photo", "Bea met Atlas.", 3)
        atlas = store.create_entity("person", "Atlas", "", "2026-03-22", user_id=1)
        vienna = store.create_entity("place", "Vienna", "", "2026-03-22", user_id=1)
        bea = store.create_entity("person", "Bea", "", "2026-03-23", user_id=1)
        store.create_relationship(
            atlas.id, "visited", vienna.id, "q", entry.id, 0.9, "run-1",
        )
        store.create_relationship(
            atlas.id, "lives_near", vienna.id, "q", later.id, 0.456, "run-1",
        )
        store.create_relationship(bea.id, "met", atlas.id, "q", later.id, 0.8, "run-1")

        assert _relationships(store, atlas.id) == (
            "Relationships for Atlas:\n"
            "  Outgoing (2):\n"
            f"    -> visited -> Vienna (entry {entry.id}, conf 0.90)\n"
            f"    -> lives_near -> Vienna (entry {later.id}, conf 0.46)\n"
            "  Incoming (1):\n"
            f"    <- met <- Bea (entry {later.id}, conf 0.80)"
        )

    def test_incoming_only(
        self, factory: ConnectionFactory, patched_user_id: int,
    ) -> None:
        repo = SQLiteEntryRepository(factory)
        store = SQLiteEntityStore(factory)
        entry = repo.create_entry("2026-03-22", "photo", "Atlas visited Vienna.", 3)
        atlas = store.create_entity("person", "Atlas", "", "2026-03-22", user_id=1)
        vienna = store.create_entity("place", "Vienna", "", "2026-03-22", user_id=1)
        store.create_relationship(
            atlas.id, "visited", vienna.id, "q", entry.id, 0.9, "run-1",
        )

        assert _relationships(store, vienna.id) == (
            "Relationships for Vienna:\n"
            "  Incoming (1):\n"
            f"    <- visited <- Atlas (entry {entry.id}, conf 0.90)"
        )

    def test_no_relationships(
        self, factory: ConnectionFactory, patched_user_id: int,
    ) -> None:
        store = SQLiteEntityStore(factory)
        atlas = store.create_entity("person", "Atlas", "", "2026-03-22", user_id=1)

        assert _relationships(store, atlas.id) == "No relationships recorded for Atlas."

    def test_unknown_entity(
        self, factory: ConnectionFactory, patched_user_id: int,
    ) -> None:
        store = SQLiteEntityStore(factory)

        assert _relationships(store, 9999) == "Entity 9999 not found."

    def test_edges_from_another_users_entries_are_left_out(
        self, factory: ConnectionFactory, patched_user_id: int,
    ) -> None:
        from journal.db.user_repository import SQLiteUserRepository

        repo = SQLiteEntryRepository(factory)
        store = SQLiteEntityStore(factory)
        other = SQLiteUserRepository(factory).create_user("other@example.com", "Other")
        mine = repo.create_entry("2026-03-22", "photo", "Atlas visited Vienna.", 3)
        theirs = repo.create_entry("2026-03-23", "photo", "Again.", 1, user_id=other.id)
        atlas = store.create_entity("person", "Atlas", "", "2026-03-22", user_id=1)
        vienna = store.create_entity("place", "Vienna", "", "2026-03-22", user_id=1)
        store.create_relationship(atlas.id, "visited", vienna.id, "q", mine.id, 0.9, "r")
        store.create_relationship(atlas.id, "liked", vienna.id, "q", theirs.id, 0.9, "r")

        assert _relationships(store, atlas.id) == (
            "Relationships for Atlas:\n"
            "  Outgoing (1):\n"
            f"    -> visited -> Vienna (entry {mine.id}, conf 0.90)"
        )


class TestGetEntityRelationshipsQueries:
    """#43 F29: the tool's query count must not grow with the number of edges."""

    @staticmethod
    def _count_statements(
        factory: ConnectionFactory, store: SQLiteEntityStore, entity_id: int,
    ) -> list[str]:
        statements: list[str] = []
        conn = factory.get()
        conn.set_trace_callback(statements.append)
        try:
            _relationships(store, entity_id)
        finally:
            conn.set_trace_callback(None)
        return statements

    def test_statement_count_does_not_grow_with_related_entities(
        self, factory: ConnectionFactory, patched_user_id: int,
    ) -> None:
        store_one, hub_one = _seed_hub(factory, related=1)
        store_four, hub_four = _seed_hub(factory, related=4)

        one = self._count_statements(factory, store_one, hub_one)
        four = self._count_statements(factory, store_four, hub_four)

        assert len(four) == len(one), (one, four)

    def test_related_entities_are_not_looked_up_one_by_one(
        self, factory: ConnectionFactory, patched_user_id: int,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        store, hub = _seed_hub(factory, related=3)
        calls: list[int] = []
        real_get_entity = store.get_entity

        def spy(entity_id: int, user_id: int | None = None) -> Any:
            calls.append(entity_id)
            return real_get_entity(entity_id, user_id=user_id)

        monkeypatch.setattr(store, "get_entity", spy)

        _relationships(store, hub)

        assert calls == [hub]
