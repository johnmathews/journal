"""Vector store interface and ChromaDB implementation."""

import logging
import threading
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

import chromadb
from chromadb.api.models.Collection import Collection

log = logging.getLogger(__name__)


@dataclass
class VectorSearchResult:
    entry_id: int
    chunk_text: str
    distance: float
    metadata: dict[str, Any]


@dataclass
class ChunkRecord:
    """A stored chunk with its embedding. Used by eval-chunking."""

    entry_id: int
    chunk_index: int
    text: str
    embedding: list[float]


@dataclass
class StoredChunk:
    """One stored chunk exactly as the store holds it. Used by the demo
    snapshot, which exports a user's chunks and puts them back unchanged."""

    id: str
    document: str
    embedding: list[float]
    metadata: dict[str, Any]


@runtime_checkable
class VectorStore(Protocol):
    def add_entry(
        self,
        entry_id: int,
        chunks: list[str],
        embeddings: list[list[float]],
        metadata: dict[str, Any],
    ) -> None: ...

    def search(
        self,
        query_embedding: list[float],
        limit: int = 10,
        where: dict[str, Any] | None = None,
    ) -> list[VectorSearchResult]: ...

    def delete_entry(self, entry_id: int) -> None: ...

    def update_entry_metadata(
        self, entry_id: int, metadata: dict[str, Any]
    ) -> None: ...

    def count(self) -> int: ...

    def get_chunks_for_entry(self, entry_id: int) -> list[ChunkRecord]: ...

    def export_user_chunks(self, user_id: int) -> list[StoredChunk]: ...

    def delete_user_chunks(self, user_id: int) -> None: ...

    def import_chunks(self, chunks: list[StoredChunk]) -> None: ...


#: Chunks per ChromaDB request when exporting or importing a whole account.
_BATCH = 500


class ChromaVectorStore:
    """ChromaDB over HTTP.

    It connects at construction when ChromaDB is up. When it is not, the
    constructor logs the error and returns anyway, and each later call tries to
    connect again. The server then starts without ChromaDB: sign-in and every
    page that does not search keep working, the search and ingestion calls raise
    the connection error, and `/health` reports `chromadb: error`. Raising here
    instead crash-looped the whole server for seven hours on 2026-12-05.
    """

    def __init__(self, host: str, port: int, collection_name: str) -> None:
        self._host = host
        self._port = port
        self._collection_name = collection_name
        self._connected: Collection | None = None
        self._connect_lock = threading.Lock()
        try:
            self._connect()
        except Exception as e:
            log.error(
                "ChromaDB at %s:%d is not reachable (%s). Starting without it; "
                "search and ingestion fail until it is back.",
                host,
                port,
                e,
            )

    def _connect(self) -> Collection:
        with self._connect_lock:
            if self._connected is None:
                client = chromadb.HttpClient(host=self._host, port=self._port)
                self._connected = client.get_or_create_collection(
                    name=self._collection_name,
                    metadata={"hnsw:space": "cosine"},
                )
                log.info(
                    "Connected to ChromaDB at %s:%d, collection '%s'",
                    self._host,
                    self._port,
                    self._collection_name,
                )
            return self._connected

    @property
    def _collection(self) -> Collection:
        """The collection, connecting first if ChromaDB was down until now."""
        return self._connected if self._connected is not None else self._connect()

    def add_entry(
        self,
        entry_id: int,
        chunks: list[str],
        embeddings: list[list[float]],
        metadata: dict[str, Any],
    ) -> None:
        ids = [f"{entry_id}-{i}" for i in range(len(chunks))]
        metadatas = [
            {**metadata, "entry_id": entry_id, "chunk_index": i} for i in range(len(chunks))
        ]

        self._collection.add(
            ids=ids,
            documents=chunks,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        log.info("Added %d chunks for entry %d", len(chunks), entry_id)

    def search(
        self,
        query_embedding: list[float],
        limit: int = 10,
        where: dict[str, Any] | None = None,
    ) -> list[VectorSearchResult]:
        kwargs: dict[str, Any] = {
            "query_embeddings": [query_embedding],
            "n_results": limit,
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            kwargs["where"] = where

        results = self._collection.query(**kwargs)

        search_results = []
        if results["ids"] and results["ids"][0]:
            for i, _doc_id in enumerate(results["ids"][0]):
                meta = results["metadatas"][0][i] if results["metadatas"] else {}
                search_results.append(
                    VectorSearchResult(
                        entry_id=meta.get("entry_id", 0),
                        chunk_text=results["documents"][0][i] if results["documents"] else "",
                        distance=results["distances"][0][i] if results["distances"] else 0.0,
                        metadata=meta,
                    )
                )
        return search_results

    def delete_entry(self, entry_id: int) -> None:
        self._collection.delete(where={"entry_id": entry_id})
        log.info("Deleted chunks for entry %d", entry_id)

    def update_entry_metadata(
        self, entry_id: int, metadata: dict[str, Any]
    ) -> None:
        """Merge ``metadata`` keys into every stored chunk of an entry.

        Used by date edits to keep per-chunk ``entry_date`` consistent
        without re-embedding. No-op when the entry has no chunks.
        """
        existing = self._collection.get(
            where={"entry_id": entry_id}, include=["metadatas"],
        )
        ids = existing.get("ids") or []
        if not ids:
            return
        merged = [{**m, **metadata} for m in existing["metadatas"]]
        self._collection.update(ids=ids, metadatas=merged)
        log.info(
            "Updated metadata %s on %d chunks for entry %d",
            sorted(metadata), len(ids), entry_id,
        )

    def count(self) -> int:
        return self._collection.count()

    def get_chunks_for_entry(self, entry_id: int) -> list[ChunkRecord]:
        """Fetch every stored chunk for one entry, including its embedding.

        Used by the eval-chunking CLI to compute cohesion/separation
        metrics without re-embedding.
        """
        results = self._collection.get(
            where={"entry_id": entry_id},
            include=["documents", "embeddings", "metadatas"],
        )
        if not results["ids"]:
            return []
        records: list[ChunkRecord] = []
        for i, _doc_id in enumerate(results["ids"]):
            meta = results["metadatas"][i] if results["metadatas"] else {}
            records.append(
                ChunkRecord(
                    entry_id=entry_id,
                    chunk_index=meta.get("chunk_index", i),
                    text=results["documents"][i] if results["documents"] else "",
                    embedding=list(results["embeddings"][i])
                    if results["embeddings"] is not None
                    else [],
                )
            )
        # Sort by chunk_index so downstream code sees them in ingestion order.
        records.sort(key=lambda r: r.chunk_index)
        return records

    def export_user_chunks(self, user_id: int) -> list[StoredChunk]:
        """Every chunk whose metadata names ``user_id``, with its embedding."""
        out: list[StoredChunk] = []
        offset = 0
        while True:
            page = self._collection.get(
                where={"user_id": user_id},
                include=["documents", "embeddings", "metadatas"],
                limit=_BATCH,
                offset=offset,
            )
            ids = page["ids"] or []
            for i, chunk_id in enumerate(ids):
                out.append(
                    StoredChunk(
                        id=chunk_id,
                        document=page["documents"][i] if page["documents"] else "",
                        embedding=[float(x) for x in page["embeddings"][i]],
                        metadata=dict(page["metadatas"][i] or {}),
                    )
                )
            if len(ids) < _BATCH:
                return out
            offset += _BATCH

    def delete_user_chunks(self, user_id: int) -> None:
        self._collection.delete(where={"user_id": user_id})
        log.info("Deleted every chunk of user %d", user_id)

    def import_chunks(self, chunks: list[StoredChunk]) -> None:
        for start in range(0, len(chunks), _BATCH):
            batch = chunks[start : start + _BATCH]
            self._collection.add(
                ids=[c.id for c in batch],
                documents=[c.document for c in batch],
                embeddings=[c.embedding for c in batch],
                metadatas=[c.metadata for c in batch],
            )
        log.info("Imported %d chunks", len(chunks))


class InMemoryVectorStore:
    """Simple in-memory vector store for testing."""

    def __init__(self) -> None:
        self._entries: dict[str, dict[str, Any]] = {}

    def add_entry(
        self,
        entry_id: int,
        chunks: list[str],
        embeddings: list[list[float]],
        metadata: dict[str, Any],
    ) -> None:
        for i, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
            doc_id = f"{entry_id}-{i}"
            self._entries[doc_id] = {
                "entry_id": entry_id,
                "chunk_text": chunk,
                "embedding": embedding,
                "metadata": {**metadata, "entry_id": entry_id, "chunk_index": i},
            }

    def search(
        self,
        query_embedding: list[float],
        limit: int = 10,
        where: dict[str, Any] | None = None,
    ) -> list[VectorSearchResult]:
        results = []
        for doc in self._entries.values():
            if where:
                skip = False
                for key, value in where.items():
                    if doc["metadata"].get(key) != value:
                        skip = True
                        break
                if skip:
                    continue

            distance = self._cosine_distance(query_embedding, doc["embedding"])
            results.append(
                VectorSearchResult(
                    entry_id=doc["entry_id"],
                    chunk_text=doc["chunk_text"],
                    distance=distance,
                    metadata=doc["metadata"],
                )
            )
        results.sort(key=lambda r: r.distance)
        return results[:limit]

    def delete_entry(self, entry_id: int) -> None:
        to_delete = [k for k, v in self._entries.items() if v["entry_id"] == entry_id]
        for k in to_delete:
            del self._entries[k]

    def update_entry_metadata(
        self, entry_id: int, metadata: dict[str, Any]
    ) -> None:
        for doc in self._entries.values():
            if doc["entry_id"] == entry_id:
                doc["metadata"].update(metadata)

    def count(self) -> int:
        return len(self._entries)

    def get_chunks_for_entry(self, entry_id: int) -> list[ChunkRecord]:
        records = [
            ChunkRecord(
                entry_id=entry_id,
                chunk_index=doc["metadata"].get("chunk_index", 0),
                text=doc["chunk_text"],
                embedding=doc["embedding"],
            )
            for doc in self._entries.values()
            if doc["entry_id"] == entry_id
        ]
        records.sort(key=lambda r: r.chunk_index)
        return records

    def export_user_chunks(self, user_id: int) -> list[StoredChunk]:
        return [
            StoredChunk(
                id=doc_id,
                document=doc["chunk_text"],
                embedding=list(doc["embedding"]),
                metadata=dict(doc["metadata"]),
            )
            for doc_id, doc in self._entries.items()
            if doc["metadata"].get("user_id") == user_id
        ]

    def delete_user_chunks(self, user_id: int) -> None:
        for doc_id in [
            k for k, v in self._entries.items() if v["metadata"].get("user_id") == user_id
        ]:
            del self._entries[doc_id]

    def import_chunks(self, chunks: list[StoredChunk]) -> None:
        for c in chunks:
            self._entries[c.id] = {
                "entry_id": c.metadata.get("entry_id", 0),
                "chunk_text": c.document,
                "embedding": list(c.embedding),
                "metadata": dict(c.metadata),
            }

    @staticmethod
    def _cosine_distance(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b, strict=True))
        norm_a = sum(x * x for x in a) ** 0.5
        norm_b = sum(x * x for x in b) ** 0.5
        if norm_a == 0 or norm_b == 0:
            return 1.0
        return 1.0 - dot / (norm_a * norm_b)
