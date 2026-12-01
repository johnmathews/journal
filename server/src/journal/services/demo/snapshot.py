"""Export and restore one demo account's rows and vectors.

A snapshot holds every row that belongs to one user, table by table, with
its primary key, plus the user's chunk vectors from ChromaDB. Restoring it
deletes the user's current rows and puts the snapshot's back, in one SQLite
transaction, then replaces the user's vectors.

Keeping primary keys is safe because every restored table with an integer
id uses ``AUTOINCREMENT``: SQLite never hands an id out twice, so no row
created since the snapshot (by any user) can hold an id the snapshot needs.
The tables without one (``user_preferences``, ``demo_feed_ledger``, the
link tables) are keyed by the user's own ids.

:data:`SNAPSHOT_TABLES` lists the restored tables parent-first; deletes run
in reverse. :data:`NOT_RESTORED` names every other table that belongs to a
user and says why it is left alone. ``tests/test_demo/test_snapshot_coverage.py``
fails when a migration adds a user-scoped table that is in neither.

Schema drift between the night a snapshot is taken and the night it is
restored is tolerated: a column the table no longer has is dropped, a new
column takes its default, and a table that no longer exists is skipped.
"""

from __future__ import annotations

import base64
import gzip
import json
import logging
import os
import shutil
from array import array
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from journal.demo_policy import DEMO_PREFERENCE_KEYS
from journal.vectorstore.store import StoredChunk

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from journal.vectorstore.store import VectorStore

log = logging.getLogger(__name__)

SNAPSHOT_FORMAT = 1


@dataclass(frozen=True)
class TableSpec:
    """One restored table and the rows of it that belong to ``:uid``."""

    name: str
    where: str
    """SQL condition selecting the user's rows; ``:uid`` is the user id."""


_ENTRIES = "(SELECT id FROM entries WHERE user_id = :uid)"
_ENTITIES = "(SELECT id FROM entities WHERE user_id = :uid)"
_STORYLINES = "(SELECT id FROM storylines WHERE user_id = :uid)"
_CONVERSATIONS = "(SELECT id FROM conversations WHERE user_id = :uid)"
_OWN = "user_id = :uid"
_BY_ENTRY = f"entry_id IN {_ENTRIES}"
_APPEARANCE_KEYS = ", ".join(f"'{k}'" for k in sorted(DEMO_PREFERENCE_KEYS))

#: Restored tables, parent-first.
SNAPSHOT_TABLES: tuple[TableSpec, ...] = (
    TableSpec("entries", _OWN),
    TableSpec("source_files", _BY_ENTRY),
    TableSpec("entry_pages", _BY_ENTRY),
    TableSpec("entry_chunks", _BY_ENTRY),
    TableSpec("entry_uncertain_spans", _BY_ENTRY),
    TableSpec("entry_people", _BY_ENTRY),
    TableSpec("entry_places", _BY_ENTRY),
    TableSpec("entry_tags", _BY_ENTRY),
    TableSpec("mood_scores", _BY_ENTRY),
    TableSpec("entities", _OWN),
    TableSpec("entity_aliases", f"entity_id IN {_ENTITIES}"),
    TableSpec("entity_mentions", f"entity_id IN {_ENTITIES} OR {_BY_ENTRY}"),
    TableSpec(
        "entity_relationships",
        f"subject_entity_id IN {_ENTITIES} OR object_entity_id IN {_ENTITIES}"
        f" OR {_BY_ENTRY}",
    ),
    TableSpec(
        "entity_merge_candidates",
        f"entity_id_a IN {_ENTITIES} OR entity_id_b IN {_ENTITIES}",
    ),
    TableSpec("entity_merge_history", f"survivor_id IN {_ENTITIES}"),
    TableSpec("entity_pair_decisions", _OWN),
    TableSpec("storylines", _OWN),
    TableSpec("storyline_chapters", f"storyline_id IN {_STORYLINES}"),
    TableSpec(
        "storyline_chapter_entries",
        "chapter_id IN (SELECT id FROM storyline_chapters"
        f" WHERE storyline_id IN {_STORYLINES})",
    ),
    TableSpec("storyline_entities", f"storyline_id IN {_STORYLINES}"),
    TableSpec("storyline_pending_entries", f"storyline_id IN {_STORYLINES}"),
    TableSpec("conversations", _OWN),
    TableSpec("conversation_messages", f"conversation_id IN {_CONVERSATIONS}"),
    TableSpec("jobs", _OWN),
    TableSpec("fitness_sync_runs", _OWN),
    TableSpec("fitness_raw_garmin", _OWN),
    TableSpec("fitness_raw_strava", _OWN),
    TableSpec("fitness_activities", _OWN),
    TableSpec("fitness_daily", _OWN),
    TableSpec("fitness_auth_state", _OWN),
    TableSpec("demo_feed_ledger", _OWN),
    # Only the keys a visitor may change. The rest (the corpus, the
    # author's pronouns) are the operator's, and a restore must not undo
    # an operator's change made since the snapshot.
    TableSpec("user_preferences", f"{_OWN} AND key IN ({_APPEARANCE_KEYS})"),
)

#: User-scoped tables the restore leaves alone, and why.
NOT_RESTORED: dict[str, str] = {
    "user_sessions": "visitors stay signed in across the nightly reset (plan D3)",
    "api_keys": "a demo account cannot create API keys (demo_policy), so none to undo",
    "user_context_files": (
        "visitors cannot write them (demo_policy); the seeds re-sync them every cycle"
    ),
}


@dataclass
class TableRows:
    columns: list[str]
    rows: list[list[Any]]


@dataclass
class Snapshot:
    """One account's rows and vectors at one moment."""

    user_id: int
    taken_at: str
    tables: dict[str, TableRows] = field(default_factory=dict)
    chunks: list[StoredChunk] = field(default_factory=list)

    def row_count(self, table: str) -> int:
        t = self.tables.get(table)
        return len(t.rows) if t else 0


# ── Taking and restoring ──────────────────────────────────────────────


def take_snapshot(
    conn: sqlite3.Connection, vector_store: VectorStore, user_id: int
) -> Snapshot:
    """Read every restored table's rows for ``user_id``, and its vectors.

    The rows are read in one transaction, so they are consistent with each
    other. The caller makes sure nothing writes the account meanwhile (the
    maintenance window), which also keeps the vectors consistent with them.
    """
    snap = Snapshot(user_id=user_id, taken_at=datetime.now(UTC).isoformat())
    conn.commit()
    conn.execute("BEGIN")
    try:
        for spec in SNAPSHOT_TABLES:
            cur = conn.execute(
                f"SELECT * FROM {spec.name} WHERE {spec.where}", {"uid": user_id}
            )
            columns = [d[0] for d in cur.description]
            snap.tables[spec.name] = TableRows(
                columns=columns, rows=[list(r) for r in cur.fetchall()]
            )
    finally:
        conn.execute("COMMIT")
    snap.chunks = vector_store.export_user_chunks(user_id)
    return snap


def restore_rows(conn: sqlite3.Connection, snap: Snapshot) -> None:
    """Replace the user's rows with the snapshot's, in one transaction."""
    uid = {"uid": snap.user_id}
    existing = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        for spec in reversed(SNAPSHOT_TABLES):
            if spec.name in existing:
                conn.execute(f"DELETE FROM {spec.name} WHERE {spec.where}", uid)
        for spec in SNAPSHOT_TABLES:
            data = snap.tables.get(spec.name)
            if data is None or not data.rows:
                continue
            if spec.name not in existing:
                log.warning("Demo restore: table %s no longer exists; skipped", spec.name)
                continue
            current = {r[1] for r in conn.execute(f"PRAGMA table_info('{spec.name}')")}
            keep = [i for i, c in enumerate(data.columns) if c in current]
            cols = ", ".join(data.columns[i] for i in keep)
            marks = ", ".join("?" for _ in keep)
            conn.executemany(
                f"INSERT INTO {spec.name} ({cols}) VALUES ({marks})",
                ([row[i] for i in keep] for row in data.rows),
            )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def restore_vectors(vector_store: VectorStore, snap: Snapshot) -> None:
    """Replace the user's chunk vectors with the snapshot's."""
    vector_store.delete_user_chunks(snap.user_id)
    vector_store.import_chunks(snap.chunks)


def restore_snapshot(
    conn: sqlite3.Connection, vector_store: VectorStore, snap: Snapshot
) -> None:
    """Put the account back exactly as the snapshot holds it.

    Rows first: if that transaction fails nothing has changed. If the
    vector half then fails, the rows are already right and the next
    successful restore repairs the vectors.
    """
    restore_rows(conn, snap)
    restore_vectors(vector_store, snap)
    log.info(
        "Demo restore: user %d back to %s (%d entries, %d chunks)",
        snap.user_id,
        snap.taken_at,
        snap.row_count("entries"),
        len(snap.chunks),
    )


# ── On disk ───────────────────────────────────────────────────────────


def _encode_value(v: Any) -> Any:
    if isinstance(v, bytes):
        return {"$bytes": base64.b64encode(v).decode("ascii")}
    return v


def _decode_value(v: Any) -> Any:
    if isinstance(v, dict) and set(v) == {"$bytes"}:
        return base64.b64decode(v["$bytes"])
    return v


def _encode_embedding(values: list[float]) -> str:
    return base64.b64encode(array("f", values).tobytes()).decode("ascii")


def _decode_embedding(text: str) -> list[float]:
    a = array("f")
    a.frombytes(base64.b64decode(text))
    return a.tolist()


def snapshot_to_dict(snap: Snapshot) -> dict[str, Any]:
    return {
        "format": SNAPSHOT_FORMAT,
        "user_id": snap.user_id,
        "taken_at": snap.taken_at,
        "tables": {
            name: {
                "columns": t.columns,
                "rows": [[_encode_value(v) for v in row] for row in t.rows],
            }
            for name, t in snap.tables.items()
        },
        "chunks": [
            {
                "id": c.id,
                "document": c.document,
                "embedding": _encode_embedding(c.embedding),
                "metadata": c.metadata,
            }
            for c in snap.chunks
        ],
    }


def snapshot_from_dict(data: dict[str, Any]) -> Snapshot:
    if data.get("format") != SNAPSHOT_FORMAT:
        raise ValueError(f"unknown demo snapshot format {data.get('format')!r}")
    return Snapshot(
        user_id=int(data["user_id"]),
        taken_at=str(data["taken_at"]),
        tables={
            name: TableRows(
                columns=list(t["columns"]),
                rows=[[_decode_value(v) for v in row] for row in t["rows"]],
            )
            for name, t in data["tables"].items()
        },
        chunks=[
            StoredChunk(
                id=c["id"],
                document=c["document"],
                embedding=_decode_embedding(c["embedding"]),
                metadata=dict(c["metadata"]),
            )
            for c in data["chunks"]
        ],
    )


class SnapshotStore:
    """Each demo account's latest snapshot, one gzipped JSON file per user.

    Writing a new snapshot keeps the previous one as ``.prev``, so a bad
    night can be rolled back by hand. The current file is only ever replaced
    in one atomic rename, never removed first, so a crash while saving leaves
    the last good snapshot in place.

    A ``user-N.cycle`` marker beside it records a cycle that began restoring
    and has not finished; the maintenance service retries such an account.
    """

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def path_for(self, user_id: int) -> Path:
        return self._dir / f"user-{user_id}.json.gz"

    def exists(self, user_id: int) -> bool:
        return self.path_for(user_id).exists()

    def saved_at(self, user_id: int) -> float | None:
        """When the current snapshot was written (epoch seconds), if any."""
        path = self.path_for(user_id)
        return path.stat().st_mtime if path.exists() else None

    def load(self, user_id: int) -> Snapshot | None:
        path = self.path_for(user_id)
        if not path.exists():
            return None
        with gzip.open(path, "rt", encoding="utf-8") as f:
            snap = snapshot_from_dict(json.load(f))
        if snap.user_id != user_id:
            raise ValueError(f"{path} holds user {snap.user_id}, not {user_id}")
        return snap

    def save(self, snap: Snapshot) -> Path:
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self.path_for(snap.user_id)
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb") as gz:
                gz.write(json.dumps(snapshot_to_dict(snap)).encode("utf-8"))
            raw.flush()
            os.fsync(raw.fileno())
        if path.exists():
            prev_tmp = path.with_name(path.name + ".prev.tmp")
            shutil.copy2(path, prev_tmp)
            os.replace(prev_tmp, path.with_name(path.name + ".prev"))
        os.replace(tmp, path)
        return path

    # ── The in-progress marker ────────────────────────────────────────

    def _marker(self, user_id: int) -> Path:
        return self._dir / f"user-{user_id}.cycle"

    def mark_in_progress(self, user_id: int) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        self._marker(user_id).write_text("cycle in progress\n", encoding="utf-8")

    def clear_in_progress(self, user_id: int) -> None:
        self._marker(user_id).unlink(missing_ok=True)

    def in_progress_since(self, user_id: int) -> float | None:
        """When the unfinished cycle started (epoch seconds), or None."""
        marker = self._marker(user_id)
        return marker.stat().st_mtime if marker.exists() else None
