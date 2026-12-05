"""ChromaVectorStore starts without ChromaDB and connects when it can.

On 2026-12-05 journal-chromadb stayed down after a VM reboot. The server raised in
ChromaVectorStore's constructor, crash-looped for about seven hours, and every
/api/* request returned 502, sign-in included. ChromaDB is needed for search and
ingestion, not to serve the app, so a missing ChromaDB must not stop the server.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from journal.services.liveness import check_chromadb
from journal.vectorstore.store import ChromaVectorStore

DOWN = ValueError("Could not connect to a Chroma server. Are you sure it is running?")


def _client(count: int = 0) -> MagicMock:
    client = MagicMock()
    client.get_or_create_collection.return_value.count.return_value = count
    return client


def test_constructs_when_chromadb_is_down() -> None:
    with patch("journal.vectorstore.store.chromadb.HttpClient", side_effect=DOWN):
        ChromaVectorStore(host="journal-chromadb", port=8000, collection_name="journal")


def test_a_call_while_down_raises_the_connection_error() -> None:
    with patch("journal.vectorstore.store.chromadb.HttpClient", side_effect=DOWN):
        store = ChromaVectorStore(host="journal-chromadb", port=8000, collection_name="journal")
        with pytest.raises(ValueError, match="Could not connect"):
            store.count()


def test_connects_once_chromadb_is_back() -> None:
    client = _client(count=7)
    with patch(
        "journal.vectorstore.store.chromadb.HttpClient", side_effect=[DOWN, DOWN, client]
    ) as http_client:
        store = ChromaVectorStore(host="journal-chromadb", port=8000, collection_name="journal")
        with pytest.raises(ValueError):
            store.count()
        assert store.count() == 7
        assert store.count() == 7
    # Once connected, it keeps the client: no new connection per call.
    assert http_client.call_count == 3
    client.get_or_create_collection.assert_called_once_with(
        name="journal", metadata={"hnsw:space": "cosine"}
    )


def test_connects_at_construction_when_chromadb_is_up() -> None:
    client = _client()
    with patch("journal.vectorstore.store.chromadb.HttpClient", return_value=client) as http_client:
        store = ChromaVectorStore(host="journal-chromadb", port=8000, collection_name="journal")
        http_client.assert_called_once_with(host="journal-chromadb", port=8000)
        store.count()
    assert http_client.call_count == 1


def test_health_reports_chromadb_down_instead_of_the_server_dying() -> None:
    with patch("journal.vectorstore.store.chromadb.HttpClient", side_effect=DOWN):
        store = ChromaVectorStore(host="journal-chromadb", port=8000, collection_name="journal")
        check = check_chromadb(store)
    assert check.status == "error"
    assert check.error is not None and "Could not connect" in check.error
