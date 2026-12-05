"""Tests for `journal.services.entity_cleanup` (function-word entities)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from journal.db.repository import SQLiteEntryRepository
from journal.entitystore.store import SQLiteEntityStore
from journal.services.entity_cleanup import (
    delete_entities,
    find_function_word_entities,
)

if TYPE_CHECKING:
    import sqlite3

    from journal.db.factory import ConnectionFactory


def _storyline(conn: sqlite3.Connection, name: str, entity_ids: list[int]) -> int:
    cur = conn.execute(
        "INSERT INTO storylines (user_id, name) VALUES (1, ?)", (name,)
    )
    sid = int(cur.lastrowid or 0)
    conn.executemany(
        "INSERT INTO storyline_entities (storyline_id, entity_id) VALUES (?, ?)",
        [(sid, e) for e in entity_ids],
    )
    conn.commit()
    return sid


def test_finds_only_function_word_names(factory: ConnectionFactory) -> None:
    store = SQLiteEntityStore(factory)
    repo = SQLiteEntryRepository(factory)
    entry = repo.create_entry("2026-05-03", "photo", "the sicknesse encreases", 3)
    junk = store.create_entity("topic", "The", "", "2026-05-03", user_id=1)
    store.create_entity("topic", "The Plague", "", "2026-05-03", user_id=1)
    conj = store.create_entity("topic", "And", "", "2026-05-03", user_id=1)
    store.create_mention(
        entity_id=junk.id, entry_id=entry.id, quote="the sicknesse",
        confidence=1.0, extraction_run_id="r",
    )

    found = find_function_word_entities(factory.get())

    assert [(f.id, f.mention_count) for f in found] == [(junk.id, 1), (conj.id, 0)]


def test_filters_by_user(factory: ConnectionFactory) -> None:
    store = SQLiteEntityStore(factory)
    store.create_entity("topic", "The", "", "2026-05-03", user_id=1)
    assert find_function_word_entities(factory.get(), user_id=99) == []


def test_delete_removes_entity_mentions_aliases_and_anchor(
    factory: ConnectionFactory,
) -> None:
    conn = factory.get()
    store = SQLiteEntityStore(factory)
    repo = SQLiteEntryRepository(factory)
    entry = repo.create_entry("2026-05-03", "photo", "in this plague time", 4)
    junk = store.create_entity("topic", "The", "", "2026-05-03", user_id=1)
    store.add_alias(junk.id, "plague")
    store.create_mention(
        entity_id=junk.id, entry_id=entry.id, quote="plague time",
        confidence=1.0, extraction_run_id="r",
    )
    london = store.create_entity("place", "London", "", "2026-05-03", user_id=1)
    sid = _storyline(conn, "The plague year", [junk.id, london.id])

    [found] = find_function_word_entities(conn)
    assert found.storyline_ids == (sid,)

    delete_entities(conn, [found.id])

    assert store.get_entity(junk.id) is None
    assert conn.execute(
        "SELECT COUNT(*) FROM entity_mentions WHERE entity_id = ?", (junk.id,)
    ).fetchone()[0] == 0
    assert conn.execute(
        "SELECT COUNT(*) FROM entity_aliases WHERE entity_id = ?", (junk.id,)
    ).fetchone()[0] == 0
    anchors = conn.execute(
        "SELECT entity_id FROM storyline_entities WHERE storyline_id = ?", (sid,)
    ).fetchall()
    assert [a[0] for a in anchors] == [london.id]


def test_delete_nothing_is_a_no_op(factory: ConnectionFactory) -> None:
    delete_entities(factory.get(), [])
