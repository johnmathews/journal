"""The demo snapshot on disk and its tolerance of schema drift (W16)."""

from __future__ import annotations

import gzip
import json
from typing import TYPE_CHECKING, Any

import pytest

from journal.services.demo.snapshot import (
    Snapshot,
    SnapshotStore,
    TableRows,
    restore_rows,
)
from journal.vectorstore.store import StoredChunk

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path


def _snap(user_id: int = 2, text: str = "Up betimes.") -> Snapshot:
    return Snapshot(
        user_id=user_id,
        taken_at="2026-01-10T02:00:00+00:00",
        tables={
            "entries": TableRows(
                columns=["id", "user_id", "entry_date", "source_type", "raw_text",
                         "word_count", "final_text"],
                rows=[[41, user_id, "2026-01-09", "imported_text_file", text, 2, text]],
            ),
            "source_files": TableRows(
                columns=["id", "entry_id", "file_path", "file_type", "file_hash", "blob"],
                rows=[],
            ),
        },
        chunks=[
            StoredChunk(
                id="41-0",
                document=text,
                embedding=[0.5, -0.25, 0.125],
                metadata={"entry_id": 41, "user_id": user_id, "entry_date": "2026-01-09"},
            )
        ],
    )


def test_round_trip(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path / "snaps")
    assert store.load(2) is None
    store.save(_snap())
    loaded = store.load(2)
    assert loaded == _snap()


def test_saving_keeps_the_previous_night_as_prev(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    store.save(_snap(text="first night"))
    store.save(_snap(text="second night"))
    prev = tmp_path / "user-2.json.gz.prev"
    with gzip.open(prev, "rt") as f:
        assert json.load(f)["tables"]["entries"]["rows"][0][4] == "first night"
    loaded = store.load(2)
    assert loaded is not None
    assert loaded.tables["entries"].rows[0][4] == "second night"
    assert not (tmp_path / "user-2.json.gz.tmp").exists()


def test_a_crash_while_saving_never_loses_the_current_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import journal.services.demo.snapshot as module

    store = SnapshotStore(tmp_path)
    store.save(_snap(text="first night"))
    real_replace = module.os.replace

    def crash_on_the_new_file(src: Any, dst: Any) -> None:
        if str(src).endswith(".json.gz.tmp"):
            raise OSError("power cut")
        real_replace(src, dst)

    monkeypatch.setattr(module.os, "replace", crash_on_the_new_file)
    with pytest.raises(OSError):
        store.save(_snap(text="second night"))
    monkeypatch.setattr(module.os, "replace", real_replace)

    loaded = store.load(2)
    assert loaded is not None
    assert loaded.tables["entries"].rows[0][4] == "first night"


def test_bytes_values_survive(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    snap = _snap()
    snap.tables["source_files"].rows.append([1, 41, "p", "t", "h", b"\x00\xff"])
    store.save(snap)
    loaded = store.load(2)
    assert loaded is not None
    assert loaded.tables["source_files"].rows[0][5] == b"\x00\xff"


def test_a_file_for_another_user_is_refused(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    store.save(_snap(user_id=3))
    (tmp_path / "user-3.json.gz").rename(tmp_path / "user-2.json.gz")
    with pytest.raises(ValueError, match="holds user 3"):
        store.load(2)


def test_restore_drops_columns_the_table_no_longer_has(db_conn: sqlite3.Connection) -> None:
    db_conn.execute(
        "INSERT OR IGNORE INTO users (id, email, display_name) VALUES (2, 'p@x', 'P')"
    )
    db_conn.commit()
    snap = _snap()
    snap.tables["entries"].columns.append("retired_column")
    snap.tables["entries"].rows[0].append("ignored")
    snap.tables["gone_table"] = TableRows(columns=["id"], rows=[[1]])

    restore_rows(db_conn, snap)

    row = db_conn.execute("SELECT id, final_text FROM entries WHERE user_id = 2").fetchone()
    assert tuple(row) == (41, "Up betimes.")


def test_a_failed_restore_changes_nothing(db_conn: sqlite3.Connection) -> None:
    db_conn.execute(
        "INSERT OR IGNORE INTO users (id, email, display_name) VALUES (2, 'p@x', 'P')"
    )
    db_conn.execute(
        "INSERT INTO entries (id, user_id, entry_date, source_type, raw_text, word_count,"
        " final_text) VALUES (7, 2, '2026-01-01', 'text_entry', 'keep me', 2, 'keep me')"
    )
    db_conn.commit()
    snap = _snap()
    snap.tables["entries"].rows.append(list(snap.tables["entries"].rows[0]))  # duplicate id

    with pytest.raises(Exception, match="UNIQUE"):
        restore_rows(db_conn, snap)

    rows = db_conn.execute("SELECT id FROM entries WHERE user_id = 2").fetchall()
    assert [r[0] for r in rows] == [7]
