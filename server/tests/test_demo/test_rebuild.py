"""Rebuilding a demo account's entities (``journal demo rebuild-entities``)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from journal.db.repository import SQLiteEntryRepository
from journal.db.storyline_repository import SQLiteStorylineRepository
from journal.entitystore.store import SQLiteEntityStore
from journal.services.demo.rebuild import (
    count_account,
    reanchor_seed_storylines,
    stale_entry_ids,
    wipe_entities,
)

if TYPE_CHECKING:
    from pathlib import Path

    from journal.db.factory import ConnectionFactory

PEPYS = 4


@pytest.fixture
def factory_with_pepys(factory: ConnectionFactory) -> ConnectionFactory:
    conn = factory.get()
    conn.execute(
        "INSERT INTO users (id, email, display_name, email_verified, is_demo)"
        " VALUES (?, 'pepys@demo.example', 'pepys', 1, 1)",
        (PEPYS,),
    )
    conn.execute(
        "INSERT INTO user_preferences (user_id, key, value) VALUES (?, 'demo_corpus', ?)",
        (PEPYS, json.dumps("pepys")),
    )
    conn.commit()
    return factory


def _seed_root(tmp_path: Path) -> Path:
    root = tmp_path / "seeds"
    (root / "pepys").mkdir(parents=True)
    (root / "pepys" / "storylines.json").write_text(
        json.dumps(
            [
                {
                    "name": "The Navy Office",
                    "description": "Work.",
                    "anchors": [["Navy Office", "the Office"], ["Sir William Coventry"]],
                },
            ]
        )
    )
    return root


def test_wipe_deletes_every_entity_of_the_account_and_marks_its_entries_stale(
    factory_with_pepys: ConnectionFactory,
) -> None:
    factory = factory_with_pepys
    entries = SQLiteEntryRepository(factory)
    store = SQLiteEntityStore(factory)
    storylines = SQLiteStorylineRepository(factory)
    entry = entries.create_entry(
        "1665-01-02", "imported_text_file", "To my Lord.", 3, user_id=PEPYS
    )
    lord = store.create_entity("person", "Lord", "", "1665-01-02", user_id=PEPYS)
    store.add_alias(lord.id, "my lord sandwich")
    store.create_mention(
        entity_id=lord.id, entry_id=entry.id, quote="my Lord", confidence=0.9,
        extraction_run_id="r1",
    )
    store.mark_entry_extracted(entry.id)
    storylines.create_storyline(user_id=PEPYS, entity_ids=[lord.id], name="The Navy Office")
    owner_entity = store.create_entity("place", "Haarlem", "", "2026-01-01", user_id=1)

    assert count_account(factory.get(), PEPYS).entities == 1
    assert wipe_entities(factory.get(), PEPYS) == 1

    conn = factory.get()
    after = count_account(conn, PEPYS)
    assert (after.entities, after.mentions, after.stale_entries) == (0, 0, 1)
    assert conn.execute("SELECT COUNT(*) FROM entity_aliases").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM storyline_entities").fetchone()[0] == 0
    # The storyline stays (its chapters are kept); only its anchor went.
    assert after.storylines == 1
    # Another account is untouched.
    assert store.get_entity(owner_entity.id, user_id=None) is not None
    assert stale_entry_ids(conn, PEPYS) == [entry.id]


def test_stale_entries_come_oldest_first(factory_with_pepys: ConnectionFactory) -> None:
    entries = SQLiteEntryRepository(factory_with_pepys)
    later = entries.create_entry("1665-03-01", "imported_text_file", "b", 1, user_id=PEPYS)
    earlier = entries.create_entry("1665-01-01", "imported_text_file", "a", 1, user_id=PEPYS)
    assert stale_entry_ids(factory_with_pepys.get(), PEPYS) == [earlier.id, later.id]


def test_reanchor_points_seed_storylines_at_the_new_entities(
    factory_with_pepys: ConnectionFactory, tmp_path: Path
) -> None:
    factory = factory_with_pepys
    store = SQLiteEntityStore(factory)
    storylines = SQLiteStorylineRepository(factory)
    old = store.create_entity("place", "Office", "", "1665-01-02", user_id=PEPYS)
    storyline = storylines.create_storyline(
        user_id=PEPYS, entity_ids=[old.id], name="The Navy Office"
    )
    wipe_entities(factory.get(), PEPYS)
    office = store.create_entity("place", "Navy Office", "", "1665-01-02", user_id=PEPYS)
    coventry = store.create_entity(
        "person", "Sir William Coventry", "", "1665-01-02", user_id=PEPYS
    )

    result = reanchor_seed_storylines(
        factory.get(), storylines, PEPYS, "pepys", root=_seed_root(tmp_path)
    )

    assert result == {"The Navy Office": sorted([office.id, coventry.id])}
    assert storylines.list_anchors(storyline.id) == sorted([office.id, coventry.id])


def test_reanchor_leaves_a_storyline_whose_anchors_match_nothing(
    factory_with_pepys: ConnectionFactory, tmp_path: Path
) -> None:
    storylines = SQLiteStorylineRepository(factory_with_pepys)
    old = SQLiteEntityStore(factory_with_pepys).create_entity(
        "place", "Office", "", "1665-01-02", user_id=PEPYS
    )
    storylines.create_storyline(user_id=PEPYS, entity_ids=[old.id], name="The Navy Office")
    wipe_entities(factory_with_pepys.get(), PEPYS)

    result = reanchor_seed_storylines(
        factory_with_pepys.get(), storylines, PEPYS, "pepys", root=_seed_root(tmp_path)
    )
    assert result == {"The Navy Office": []}
