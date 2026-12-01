"""Every write path needs an explicit owner (W1, finding F15).

Before W1, ingestion, entity creation and the ingest workers silently
fell back to user 1 (the owner) when no ``user_id`` was given — a new
caller that forgot the user wrote into the owner's journal instead of
failing. These tests pin the new rule: no user, no write.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from journal.db.repository import SQLiteEntryRepository
from journal.entitystore.store import SQLiteEntityStore
from journal.services.backfill import rechunk_entries
from journal.services.chunking import FixedTokenChunker
from journal.services.entity_extraction import EntityExtractionService
from journal.services.ingestion import IngestionService
from journal.services.ingestion.ownership import MissingUserError
from journal.vectorstore.store import InMemoryVectorStore

if TYPE_CHECKING:
    from journal.db.factory import ConnectionFactory

USER_2 = 2


@pytest.fixture
def two_user_factory(factory: ConnectionFactory) -> ConnectionFactory:
    conn = factory.get()
    conn.execute(
        "INSERT INTO users (id, email, display_name, is_admin, email_verified)"
        " VALUES (2, 'user2@test.com', 'User Two', 0, 1)"
    )
    conn.commit()
    return factory


@pytest.fixture
def repo(two_user_factory: ConnectionFactory) -> SQLiteEntryRepository:
    return SQLiteEntryRepository(two_user_factory)


@pytest.fixture
def vector_store() -> InMemoryVectorStore:
    return InMemoryVectorStore()


@pytest.fixture
def ingestion(
    repo: SQLiteEntryRepository, vector_store: InMemoryVectorStore,
) -> IngestionService:
    embeddings = MagicMock()
    embeddings.embed_texts.side_effect = lambda texts: [[0.1, 0.2, 0.3] for _ in texts]
    return IngestionService(
        repository=repo,
        vector_store=vector_store,
        ocr_provider=MagicMock(),
        transcription_provider=MagicMock(),
        embeddings_provider=embeddings,
        chunker=FixedTokenChunker(max_tokens=150, overlap_tokens=40),
        preprocess_images=False,
    )


def _vector_owners(store: InMemoryVectorStore, entry_id: int) -> set[int]:
    return {
        doc["metadata"]["user_id"]
        for doc in store._entries.values()  # noqa: SLF001 — test double
        if doc["entry_id"] == entry_id
    }


class TestIngestionNeedsAUser:
    def test_ingest_text_without_user_is_refused(
        self, ingestion: IngestionService, repo: SQLiteEntryRepository,
    ) -> None:
        with pytest.raises(TypeError, match="user_id"):
            ingestion.ingest_text("A day with no owner.", "2026-04-12")  # type: ignore[call-arg]
        assert repo.list_entries(user_id=None) == []

    def test_ingest_text_with_none_user_is_refused(
        self, ingestion: IngestionService, repo: SQLiteEntryRepository,
    ) -> None:
        with pytest.raises(MissingUserError, match="no user"):
            ingestion.ingest_text(
                "A day with no owner.", "2026-04-12",
                user_id=None,  # type: ignore[arg-type]
            )
        assert repo.list_entries(user_id=None) == []

    def test_ingest_image_with_none_user_is_refused_before_ocr(
        self, ingestion: IngestionService,
    ) -> None:
        """The guard runs before any paid provider call."""
        with pytest.raises(MissingUserError):
            ingestion.ingest_image(
                b"img", "image/jpeg", "2026-04-12",
                user_id=None,  # type: ignore[arg-type]
            )
        ingestion._ocr.extract.assert_not_called()  # noqa: SLF001

    def test_ingest_voice_with_none_user_is_refused_before_transcription(
        self, ingestion: IngestionService,
    ) -> None:
        with pytest.raises(MissingUserError):
            ingestion.ingest_voice(
                b"audio", "audio/webm", "2026-04-12",
                user_id=None,  # type: ignore[arg-type]
            )
        ingestion._transcription.transcribe.assert_not_called()  # noqa: SLF001


class TestReembedKeepsTheOwner:
    def test_update_entry_text_tags_vectors_with_the_owner(
        self,
        ingestion: IngestionService,
        repo: SQLiteEntryRepository,
        vector_store: InMemoryVectorStore,
    ) -> None:
        """The MCP tool passes ``user_id``; the vectors must carry it."""
        entry = ingestion.ingest_text("User two wrote this.", "2026-04-12", user_id=USER_2)

        ingestion.update_entry_text(entry.id, "User two corrected this.", user_id=USER_2)

        assert _vector_owners(vector_store, entry.id) == {USER_2}

    def test_update_entry_text_cannot_touch_another_users_entry(
        self, ingestion: IngestionService,
    ) -> None:
        entry = ingestion.ingest_text("User two wrote this.", "2026-04-12", user_id=USER_2)

        with pytest.raises(ValueError, match="not found"):
            ingestion.update_entry_text(entry.id, "Hijacked.", user_id=1)

    def test_rechunk_entries_keeps_each_entrys_owner(
        self,
        ingestion: IngestionService,
        repo: SQLiteEntryRepository,
        vector_store: InMemoryVectorStore,
    ) -> None:
        """``journal rechunk`` re-embeds every user's entries; each entry's
        vectors must stay tagged with its own owner, or user 2's text
        lands in user 1's semantic search."""
        mine = ingestion.ingest_text("The owner's day.", "2026-04-12", user_id=1)
        theirs = ingestion.ingest_text("User two's day.", "2026-04-12", user_id=USER_2)

        result = rechunk_entries(ingestion, repo)

        assert result.errors == []
        assert _vector_owners(vector_store, mine.id) == {1}
        assert _vector_owners(vector_store, theirs.id) == {USER_2}


class TestEntitiesNeedAUser:
    def test_create_entity_without_user_is_refused(
        self, two_user_factory: ConnectionFactory,
    ) -> None:
        store = SQLiteEntityStore(two_user_factory)
        with pytest.raises(TypeError, match="user_id"):
            store.create_entity("person", "Atlas", "a dog", "2026-04-01")  # type: ignore[call-arg]

    def test_resolve_entity_without_user_is_refused(
        self,
        two_user_factory: ConnectionFactory,
        repo: SQLiteEntryRepository,
    ) -> None:
        store = SQLiteEntityStore(two_user_factory)
        embeddings = MagicMock()
        embeddings.embed_query.return_value = [0.0] * 8
        service = EntityExtractionService(
            repository=repo,
            entity_store=store,
            extraction_provider=MagicMock(),
            embeddings_provider=embeddings,
            author_name="John",
        )

        with pytest.raises(MissingUserError):
            service._resolve_entity(  # noqa: SLF001
                "Atlas", "person", "a dog", [], "2026-04-01", user_id=None,
            )
        assert store.list_entities(user_id=None) == []
