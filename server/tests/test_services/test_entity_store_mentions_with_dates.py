"""Tests for ``SQLiteEntityStore.get_mentions_with_dates_for_entity`` (#43 F29).

The API's mentions route reads each mention's entry date from this one joined
query instead of fetching every mention's entry separately.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from journal.db.repository import SQLiteEntryRepository
from journal.db.user_repository import SQLiteUserRepository
from journal.entitystore.store import SQLiteEntityStore

if TYPE_CHECKING:
    from journal.db.factory import ConnectionFactory


def _seed(factory: ConnectionFactory) -> tuple[SQLiteEntityStore, int, int, list[int]]:
    """Atlas is mentioned in three of user 1's entries and one of another user's.

    Returns ``(store, atlas_id, other_user_id, user_1_entry_ids)``.
    """
    repo = SQLiteEntryRepository(factory)
    store = SQLiteEntityStore(factory)
    other = SQLiteUserRepository(factory).create_user("other@example.com", "Other")
    atlas = store.create_entity("person", "Atlas", "", "2026-03-01", user_id=1)
    entry_ids: list[int] = []
    for day in ("2026-03-01", "2026-03-05", "2026-03-03"):
        entry = repo.create_entry(day, "photo", "Atlas.", 1)
        store.create_mention(atlas.id, entry.id, f"q {day}", 0.9, "run-1")
        entry_ids.append(entry.id)
    theirs = repo.create_entry("2026-03-09", "photo", "Atlas.", 1, user_id=other.id)
    store.create_mention(atlas.id, theirs.id, "theirs", 0.9, "run-2")
    return store, atlas.id, other.id, entry_ids


def test_pairs_each_mention_with_its_entry_date(factory: ConnectionFactory) -> None:
    store, atlas_id, _, entry_ids = _seed(factory)

    pairs = store.get_mentions_with_dates_for_entity(atlas_id, user_id=1)

    dates = {
        entry_ids[0]: "2026-03-01",
        entry_ids[1]: "2026-03-05",
        entry_ids[2]: "2026-03-03",
    }
    assert [(m.entry_id, d) for m, d in pairs] == [
        (eid, dates[eid]) for eid in reversed(entry_ids)
    ]


def test_same_mentions_and_order_as_get_mentions_for_entity(
    factory: ConnectionFactory,
) -> None:
    store, atlas_id, _, _ = _seed(factory)

    for kwargs in ({"user_id": 1}, {"user_id": None}, {"user_id": 1, "limit": 2, "offset": 1}):
        plain = store.get_mentions_for_entity(atlas_id, **kwargs)  # type: ignore[arg-type]
        dated = store.get_mentions_with_dates_for_entity(atlas_id, **kwargs)  # type: ignore[arg-type]
        assert [m for m, _ in dated] == plain, kwargs


def test_another_users_mentions_are_not_returned(factory: ConnectionFactory) -> None:
    store, atlas_id, other_id, entry_ids = _seed(factory)

    mine = store.get_mentions_with_dates_for_entity(atlas_id, user_id=1)
    theirs = store.get_mentions_with_dates_for_entity(atlas_id, user_id=other_id)

    assert sorted(m.entry_id for m, _ in mine) == sorted(entry_ids)
    assert [(m.quote, d) for m, d in theirs] == [("theirs", "2026-03-09")]


def test_unscoped_call_returns_every_users_mentions(factory: ConnectionFactory) -> None:
    store, atlas_id, _, _ = _seed(factory)

    pairs = store.get_mentions_with_dates_for_entity(atlas_id)

    assert len(pairs) == 4
    assert "2026-03-09" in {d for _, d in pairs}


def test_one_statement(factory: ConnectionFactory) -> None:
    store, atlas_id, _, _ = _seed(factory)
    statements: list[str] = []
    conn = factory.get()
    conn.set_trace_callback(statements.append)
    try:
        store.get_mentions_with_dates_for_entity(atlas_id, user_id=1)
    finally:
        conn.set_trace_callback(None)

    assert len(statements) == 1, statements
