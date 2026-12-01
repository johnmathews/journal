"""Guard: the demo restore covers every table that belongs to a user (W16).

A table belongs to a user when it has a ``user_id`` column or a foreign key
chain to a table that does. Each such table must be restored
(:data:`SNAPSHOT_TABLES`) or named in :data:`NOT_RESTORED` with a reason, so a
migration that adds user data cannot slip past the nightly reset unnoticed.
"""

from __future__ import annotations

import sqlite3

import pytest

from journal.db.migrations import run_migrations
from journal.services.demo.snapshot import NOT_RESTORED, SNAPSHOT_TABLES


def _fresh_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    run_migrations(conn)
    return conn


def user_scoped_tables(conn: sqlite3.Connection) -> set[str]:
    """Tables with a ``user_id`` column or an FK chain to such a table."""
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT LIKE 'sqlite_%'"
        )
    ]
    parents: dict[str, set[str]] = {
        t: {r[2] for r in conn.execute(f"PRAGMA foreign_key_list('{t}')")}
        for t in tables
    }
    scoped = {
        t
        for t in tables
        if "user_id" in {r[1] for r in conn.execute(f"PRAGMA table_info('{t}')")}
    }
    changed = True
    while changed:
        changed = False
        for t in tables:
            if t not in scoped and parents[t] & scoped:
                scoped.add(t)
                changed = True
    return scoped - {"users"}


def test_every_user_scoped_table_is_restored_or_excused() -> None:
    conn = _fresh_db()
    covered = {s.name for s in SNAPSHOT_TABLES} | set(NOT_RESTORED)
    missing = sorted(user_scoped_tables(conn) - covered)
    assert missing == [], (
        f"user-scoped tables the demo restore ignores: {missing}. Add each to "
        "SNAPSHOT_TABLES or, with a reason, to NOT_RESTORED "
        "(journal/services/demo/snapshot.py)."
    )


def test_restored_and_excused_tables_exist_and_do_not_overlap() -> None:
    conn = _fresh_db()
    tables = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    restored = [s.name for s in SNAPSHOT_TABLES]
    assert len(restored) == len(set(restored))
    assert not set(restored) & set(NOT_RESTORED)
    assert set(restored) <= tables
    assert set(NOT_RESTORED) <= tables
    assert all(why.strip() for why in NOT_RESTORED.values())


@pytest.mark.parametrize("spec", SNAPSHOT_TABLES, ids=lambda s: s.name)
def test_each_scope_condition_runs(spec: object) -> None:
    conn = _fresh_db()
    conn.execute(
        f"SELECT COUNT(*) FROM {spec.name} WHERE {spec.where}",  # type: ignore[attr-defined]
        {"uid": 2},
    )


def test_tables_are_ordered_parent_first() -> None:
    """Every FK parent that is itself restored comes earlier in the list."""
    conn = _fresh_db()
    position = {s.name: i for i, s in enumerate(SNAPSHOT_TABLES)}
    for spec in SNAPSHOT_TABLES:
        for row in conn.execute(f"PRAGMA foreign_key_list('{spec.name}')"):
            parent = row[2]
            if parent in position and parent != spec.name:
                assert position[parent] < position[spec.name], (
                    f"{spec.name} is restored before its parent {parent}"
                )
