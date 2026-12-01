"""The vector half of the demo restore, against a real ChromaDB (W16).

The unit tests use the in-memory store; this checks the ChromaDB calls:
paging through more chunks than one request returns, the ``user_id`` filter,
and that a restore leaves another user's vectors alone.
"""

from __future__ import annotations

import contextlib
import uuid
from typing import TYPE_CHECKING

import pytest

from journal.services.demo.snapshot import Snapshot, SnapshotStore, restore_vectors
from journal.vectorstore import store as store_module
from journal.vectorstore.store import ChromaVectorStore
from tests.integration.conftest import chroma_endpoint

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.integration


@pytest.fixture
def chroma_store() -> Iterator[ChromaVectorStore]:
    host, port = chroma_endpoint()
    collection = f"itest-demo-{uuid.uuid4().hex[:12]}"
    store = ChromaVectorStore(host=host, port=port, collection_name=collection)
    yield store
    with contextlib.suppress(Exception):
        store._client.delete_collection(collection)  # noqa: SLF001


def _add(store: ChromaVectorStore, entry_id: int, user_id: int, chunks: int = 2) -> None:
    store.add_entry(
        entry_id,
        [f"entry {entry_id} chunk {i}" for i in range(chunks)],
        [[float(entry_id), float(i), 0.5, 0.25] for i in range(chunks)],
        {"user_id": user_id, "entry_date": "2026-01-01"},
    )


def test_export_pages_through_every_chunk_of_one_user(
    chroma_store: ChromaVectorStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "_BATCH", 3)  # force several pages
    for entry_id in range(1, 6):
        _add(chroma_store, entry_id, user_id=2)
    _add(chroma_store, 99, user_id=1)

    chunks = chroma_store.export_user_chunks(2)

    assert sorted(c.id for c in chunks) == sorted(f"{e}-{i}" for e in range(1, 6) for i in (0, 1))
    one = next(c for c in chunks if c.id == "3-1")
    assert one.document == "entry 3 chunk 1"
    assert one.embedding == [3.0, 1.0, 0.5, 0.25]
    assert one.metadata["user_id"] == 2 and one.metadata["entry_id"] == 3


def test_restore_puts_a_users_vectors_back_and_spares_everyone_else(
    chroma_store: ChromaVectorStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "_BATCH", 3)
    _add(chroma_store, 1, user_id=2)
    _add(chroma_store, 2, user_id=2)
    _add(chroma_store, 50, user_id=1)
    owner_before = sorted(c.id for c in chroma_store.export_user_chunks(1))

    # Snapshot through the file store, as the cycle does.
    files = SnapshotStore(tmp_path)
    files.save(
        Snapshot(user_id=2, taken_at="t", chunks=chroma_store.export_user_chunks(2))
    )

    # A visitor's day: one entry deleted, one added.
    chroma_store.delete_entry(1)
    _add(chroma_store, 3, user_id=2)

    loaded = files.load(2)
    assert loaded is not None
    restore_vectors(chroma_store, loaded)

    after = chroma_store.export_user_chunks(2)
    assert sorted(c.id for c in after) == ["1-0", "1-1", "2-0", "2-1"]
    assert next(c for c in after if c.id == "1-1").embedding == [1.0, 1.0, 0.5, 0.25]
    assert sorted(c.id for c in chroma_store.export_user_chunks(1)) == owner_before
    hits = chroma_store.search([1.0, 1.0, 0.5, 0.25], limit=1, where={"user_id": 2})
    assert hits and hits[0].entry_id == 1
