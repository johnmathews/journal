"""Find and delete entities whose name is only function words ("The", "And").

Extraction made such entities before it learned to refuse them (see
``providers/extraction.py::_longest_canonical_substring_in_quote``). Each
one is junk, and its aliases ("office", "plague") pull later mentions into
it, so ``journal purge-function-word-entities`` deletes them.

Mentions, aliases, relationships and merge rows cascade with the entity.
``storyline_entities`` does not cascade, so a storyline's anchor on one of
these entities is removed first; the storyline keeps its other anchors.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from journal.services.entity_naming import is_function_words_only

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Sequence

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FunctionWordEntity:
    """One entity to delete, with what goes with it."""

    id: int
    user_id: int
    entity_type: str
    canonical_name: str
    mention_count: int
    storyline_ids: tuple[int, ...]


def find_function_word_entities(
    conn: sqlite3.Connection, user_id: int | None = None
) -> list[FunctionWordEntity]:
    """Every entity (of one user, or of all) named only with function words."""
    sql = "SELECT id, user_id, entity_type, canonical_name FROM entities"
    params: list[int] = []
    if user_id is not None:
        sql += " WHERE user_id = ?"
        params.append(user_id)
    sql += " ORDER BY user_id, id"
    found: list[FunctionWordEntity] = []
    for row in conn.execute(sql, params).fetchall():
        if not is_function_words_only(row[3]):
            continue
        mentions = conn.execute(
            "SELECT COUNT(*) FROM entity_mentions WHERE entity_id = ?", (row[0],)
        ).fetchone()[0]
        storylines = tuple(
            r[0]
            for r in conn.execute(
                "SELECT storyline_id FROM storyline_entities WHERE entity_id = ?"
                " ORDER BY storyline_id",
                (row[0],),
            )
        )
        found.append(
            FunctionWordEntity(
                id=int(row[0]),
                user_id=int(row[1]),
                entity_type=str(row[2]),
                canonical_name=str(row[3]),
                mention_count=int(mentions),
                storyline_ids=storylines,
            )
        )
    return found


def delete_entities(conn: sqlite3.Connection, entity_ids: Sequence[int]) -> None:
    """Delete the entities, and their storyline anchors, in one transaction."""
    if not entity_ids:
        return
    marks = ", ".join("?" for _ in entity_ids)
    ids = list(entity_ids)
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(f"DELETE FROM storyline_entities WHERE entity_id IN ({marks})", ids)
        conn.execute(f"DELETE FROM entities WHERE id IN ({marks})", ids)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    log.info("Deleted %d function-word entities: %s", len(ids), ids)
