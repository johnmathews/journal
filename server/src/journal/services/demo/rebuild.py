"""Rebuild a demo account's entities from scratch (``journal demo rebuild-entities``).

Used after an extraction fix, when the account's entities were made by the
old code. Re-running extraction over them is not enough: the old entities'
names and aliases would pull the new mentions straight back (stage a/b
matching), so every entity of the account is deleted first and each entry is
marked stale. The CLI then extracts the stale entries oldest first, points
the seed storylines at the new entities, and saves a new snapshot so the
nightly restore keeps the result.

Storylines and their chapters stay: chapters are drawn from entries, and only
the anchors change.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from journal.services.demo.seeds import load_storylines, resolve_anchor

if TYPE_CHECKING:
    import sqlite3
    from importlib.resources.abc import Traversable
    from pathlib import Path

    from journal.db.storyline_repository import SQLiteStorylineRepository

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AccountCounts:
    entities: int
    mentions: int
    entries: int
    stale_entries: int
    storylines: int


def count_account(conn: sqlite3.Connection, user_id: int) -> AccountCounts:
    def one(sql: str) -> int:
        return int(conn.execute(sql, (user_id,)).fetchone()[0])

    return AccountCounts(
        entities=one("SELECT COUNT(*) FROM entities WHERE user_id = ?"),
        mentions=one(
            "SELECT COUNT(*) FROM entity_mentions m JOIN entities e ON e.id = m.entity_id"
            " WHERE e.user_id = ?"
        ),
        entries=one("SELECT COUNT(*) FROM entries WHERE user_id = ?"),
        stale_entries=one(
            "SELECT COUNT(*) FROM entries WHERE user_id = ? AND entity_extraction_stale = 1"
        ),
        storylines=one("SELECT COUNT(*) FROM storylines WHERE user_id = ?"),
    )


def wipe_entities(conn: sqlite3.Connection, user_id: int) -> int:
    """Delete every entity of the account and mark every entry stale, in one
    transaction. Returns how many entities went.

    Mentions, aliases, relationships, merge rows and pair decisions cascade.
    ``storyline_entities`` does not, so the anchors go first.
    """
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "DELETE FROM storyline_entities WHERE entity_id IN"
            " (SELECT id FROM entities WHERE user_id = ?)",
            (user_id,),
        )
        deleted = conn.execute("DELETE FROM entities WHERE user_id = ?", (user_id,)).rowcount
        conn.execute(
            "UPDATE entries SET entity_extraction_stale = 1 WHERE user_id = ?", (user_id,)
        )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    log.info("Deleted all %d entities of user %d", deleted, user_id)
    return int(deleted)


def stale_entry_ids(conn: sqlite3.Connection, user_id: int) -> list[int]:
    """The account's entries still to extract, oldest first."""
    rows = conn.execute(
        "SELECT id FROM entries WHERE user_id = ? AND entity_extraction_stale = 1"
        " ORDER BY entry_date, id",
        (user_id,),
    ).fetchall()
    return [int(r[0]) for r in rows]


def reanchor_seed_storylines(
    conn: sqlite3.Connection,
    storylines: SQLiteStorylineRepository,
    user_id: int,
    corpus: str,
    *,
    root: Traversable | Path | None = None,
) -> dict[str, list[int]]:
    """Point each of the account's seed storylines at the entities its seed's
    anchor names now match. Returns the new anchors by storyline name; an
    empty list means none matched and the storyline was left as it was."""
    seeds = {seed.name: seed for seed in load_storylines(corpus, root)}  # type: ignore[arg-type]
    result: dict[str, list[int]] = {}
    for storyline in storylines.list_storylines(user_id, limit=1000):
        seed = seeds.get(storyline.name)
        if seed is None:
            continue
        anchors = sorted(
            {
                eid
                for slot in seed.anchors
                if (eid := resolve_anchor(conn, user_id, slot)) is not None
            }
        )
        if anchors:
            storylines.set_anchors(storyline.id, anchors)
        else:
            log.warning("No entity matches any anchor of storyline %r", storyline.name)
        result[storyline.name] = anchors
    return result
