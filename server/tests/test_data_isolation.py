"""Integration tests for per-user data isolation.

Verifies that user 1 cannot see, modify, or delete user 2's data
across all repository layers: entries, entities, and jobs.
"""

import sqlite3

import pytest

from journal.db.factory import ConnectionFactory
from journal.db.jobs_repository import SQLiteJobRepository
from journal.db.migrations import run_migrations
from journal.db.repository import SQLiteEntryRepository
from journal.entitystore.store import SQLiteEntityStore

# ---- Fixtures ---------------------------------------------------------------

USER_1 = 1  # admin, created by migration
USER_2 = 2  # second user, inserted in fixture


@pytest.fixture
def isolation_factory(tmp_path: pytest.TempPathFactory) -> ConnectionFactory:
    """Migrated DB with two users."""
    db_path = tmp_path / "isolation.db"  # type: ignore[operator]
    f = ConnectionFactory(db_path)
    conn = f.get()
    run_migrations(conn)
    conn.execute(
        "INSERT INTO users (email, display_name, is_admin, email_verified) "
        "VALUES ('user2@test.com', 'User Two', 0, 1)"
    )
    conn.commit()
    return f


@pytest.fixture
def conn(isolation_factory: ConnectionFactory) -> sqlite3.Connection:
    return isolation_factory.get()


@pytest.fixture
def repo(isolation_factory: ConnectionFactory) -> SQLiteEntryRepository:
    return SQLiteEntryRepository(isolation_factory)


@pytest.fixture
def entity_store(isolation_factory: ConnectionFactory) -> SQLiteEntityStore:
    return SQLiteEntityStore(isolation_factory)


@pytest.fixture
def jobs_repo(isolation_factory: ConnectionFactory) -> SQLiteJobRepository:
    return SQLiteJobRepository(isolation_factory)


# ---- Entry Repository Isolation ---------------------------------------------


class TestEntryGetIsolation:
    """get_entry must be scoped by user_id."""

    def test_owner_can_fetch_own_entry(self, repo: SQLiteEntryRepository) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "User 1 text", 3, user_id=USER_1)
        fetched = repo.get_entry(entry.id, user_id=USER_1)
        assert fetched is not None
        assert fetched.id == entry.id

    def test_other_user_cannot_fetch_entry(self, repo: SQLiteEntryRepository) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "User 1 text", 3, user_id=USER_1)
        fetched = repo.get_entry(entry.id, user_id=USER_2)
        assert fetched is None

    def test_no_user_id_bypasses_filter(self, repo: SQLiteEntryRepository) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "User 1 text", 3, user_id=USER_1)
        fetched = repo.get_entry(entry.id, user_id=None)
        assert fetched is not None


class TestEntryListIsolation:
    """list_entries must be scoped by user_id."""

    def test_list_entries_only_shows_own(self, repo: SQLiteEntryRepository) -> None:
        repo.create_entry("2026-04-01", "photo", "User 1 first", 3, user_id=USER_1)
        repo.create_entry("2026-04-02", "photo", "User 1 second", 3, user_id=USER_1)
        repo.create_entry("2026-04-01", "photo", "User 2 first", 3, user_id=USER_2)

        u1_entries = repo.list_entries(user_id=USER_1)
        u2_entries = repo.list_entries(user_id=USER_2)

        assert len(u1_entries) == 2
        assert all(e.user_id == USER_1 for e in u1_entries)
        assert len(u2_entries) == 1
        assert u2_entries[0].user_id == USER_2

    def test_list_entries_no_user_id_returns_all(self, repo: SQLiteEntryRepository) -> None:
        repo.create_entry("2026-04-01", "photo", "User 1", 2, user_id=USER_1)
        repo.create_entry("2026-04-01", "photo", "User 2", 2, user_id=USER_2)

        all_entries = repo.list_entries(user_id=None)
        assert len(all_entries) == 2


class TestEntryDateIsolation:
    """get_entries_by_date must be scoped by user_id."""

    def test_entries_by_date_scoped(self, repo: SQLiteEntryRepository) -> None:
        date = "2026-04-10"
        repo.create_entry(date, "photo", "User 1 diary", 3, user_id=USER_1)
        repo.create_entry(date, "voice", "User 2 diary", 3, user_id=USER_2)

        u1 = repo.get_entries_by_date(date, user_id=USER_1)
        u2 = repo.get_entries_by_date(date, user_id=USER_2)

        assert len(u1) == 1
        assert u1[0].raw_text == "User 1 diary"
        assert len(u2) == 1
        assert u2[0].raw_text == "User 2 diary"


class TestEntrySearchIsolation:
    """FTS5 search must be scoped by user_id."""

    def test_search_text_scoped(self, repo: SQLiteEntryRepository) -> None:
        repo.create_entry("2026-04-01", "photo", "Vienna trip was great", 5, user_id=USER_1)
        repo.create_entry("2026-04-01", "photo", "Vienna is beautiful", 3, user_id=USER_2)

        u1_results = repo.search_text("Vienna", user_id=USER_1)
        u2_results = repo.search_text("Vienna", user_id=USER_2)

        assert len(u1_results) == 1
        assert u1_results[0].user_id == USER_1
        assert len(u2_results) == 1
        assert u2_results[0].user_id == USER_2

    def test_search_text_with_snippets_scoped(self, repo: SQLiteEntryRepository) -> None:
        repo.create_entry("2026-04-01", "photo", "Coffee in Prague morning", 4, user_id=USER_1)
        repo.create_entry("2026-04-01", "photo", "Coffee in London afternoon", 4, user_id=USER_2)

        u1_results = repo.search_text_with_snippets("Coffee", user_id=USER_1)
        u2_results = repo.search_text_with_snippets("Coffee", user_id=USER_2)

        assert len(u1_results) == 1
        assert u1_results[0][0].user_id == USER_1
        assert len(u2_results) == 1
        assert u2_results[0][0].user_id == USER_2

    def test_count_text_matches_scoped(self, repo: SQLiteEntryRepository) -> None:
        repo.create_entry("2026-04-01", "photo", "Running in the park", 5, user_id=USER_1)
        repo.create_entry("2026-04-02", "photo", "Running on the beach", 5, user_id=USER_1)
        repo.create_entry("2026-04-01", "photo", "Running errands today", 3, user_id=USER_2)

        assert repo.count_text_matches("Running", user_id=USER_1) == 2
        assert repo.count_text_matches("Running", user_id=USER_2) == 1


class TestEntryStatisticsIsolation:
    """get_statistics and count_entries must be scoped by user_id."""

    def test_statistics_scoped(self, repo: SQLiteEntryRepository) -> None:
        repo.create_entry("2026-04-01", "photo", "Short entry", 2, user_id=USER_1)
        repo.create_entry("2026-04-02", "photo", "Another entry here", 3, user_id=USER_1)
        repo.create_entry("2026-04-01", "voice", "Voice note from user two", 5, user_id=USER_2)

        stats_1 = repo.get_statistics(user_id=USER_1)
        stats_2 = repo.get_statistics(user_id=USER_2)

        assert stats_1.total_entries == 2
        assert stats_1.total_words == 5  # 2 + 3
        assert stats_2.total_entries == 1
        assert stats_2.total_words == 5

    def test_count_entries_scoped(self, repo: SQLiteEntryRepository) -> None:
        repo.create_entry("2026-04-01", "photo", "One", 1, user_id=USER_1)
        repo.create_entry("2026-04-02", "photo", "Two", 1, user_id=USER_1)
        repo.create_entry("2026-04-03", "photo", "Three", 1, user_id=USER_1)
        repo.create_entry("2026-04-01", "photo", "Uno", 1, user_id=USER_2)

        assert repo.count_entries(user_id=USER_1) == 3
        assert repo.count_entries(user_id=USER_2) == 1


class TestEntryMutationIsolation:
    """delete_entry, update_final_text, verify_doubts must not cross user boundaries."""

    def test_delete_entry_blocked_for_other_user(self, repo: SQLiteEntryRepository) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "Private data", 2, user_id=USER_1)
        deleted = repo.delete_entry(entry.id, user_id=USER_2)
        assert deleted is False
        # Entry must still exist for user 1
        assert repo.get_entry(entry.id, user_id=USER_1) is not None

    def test_delete_entry_succeeds_for_owner(self, repo: SQLiteEntryRepository) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "Delete me", 2, user_id=USER_1)
        deleted = repo.delete_entry(entry.id, user_id=USER_1)
        assert deleted is True
        assert repo.get_entry(entry.id) is None

    def test_update_final_text_blocked_for_other_user(
        self, repo: SQLiteEntryRepository
    ) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "Original text", 2, user_id=USER_1)
        result = repo.update_final_text(entry.id, "Hacked text", 2, 0, user_id=USER_2)
        assert result is None
        # Original text must remain intact
        original = repo.get_entry(entry.id, user_id=USER_1)
        assert original is not None
        assert original.final_text == "Original text"

    def test_update_final_text_succeeds_for_owner(
        self, repo: SQLiteEntryRepository
    ) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "Original text", 2, user_id=USER_1)
        result = repo.update_final_text(entry.id, "Corrected text", 2, 1, user_id=USER_1)
        assert result is not None
        assert result.final_text == "Corrected text"

    def test_verify_doubts_blocked_for_other_user(
        self, repo: SQLiteEntryRepository
    ) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "Doubtful text", 2, user_id=USER_1)
        result = repo.verify_doubts(entry.id, user_id=USER_2)
        assert result is False
        # doubts_verified must remain False for the entry
        fetched = repo.get_entry(entry.id, user_id=USER_1)
        assert fetched is not None
        assert fetched.doubts_verified is False

    def test_verify_doubts_succeeds_for_owner(
        self, repo: SQLiteEntryRepository
    ) -> None:
        entry = repo.create_entry("2026-04-01", "photo", "Doubtful text", 2, user_id=USER_1)
        result = repo.verify_doubts(entry.id, user_id=USER_1)
        assert result is True
        fetched = repo.get_entry(entry.id, user_id=USER_1)
        assert fetched is not None
        assert fetched.doubts_verified is True


# ---- Entity Store Isolation -------------------------------------------------


class TestEntityGetIsolation:
    """get_entity and get_entity_by_name must be scoped by user_id."""

    def test_owner_can_fetch_own_entity(self, entity_store: SQLiteEntityStore) -> None:
        entity = entity_store.create_entity(
            "person", "Atlas", "a dog", "2026-04-01", user_id=USER_1
        )
        fetched = entity_store.get_entity(entity.id, user_id=USER_1)
        assert fetched is not None
        assert fetched.id == entity.id

    def test_other_user_cannot_fetch_entity(self, entity_store: SQLiteEntityStore) -> None:
        entity = entity_store.create_entity(
            "person", "Atlas", "a dog", "2026-04-01", user_id=USER_1
        )
        fetched = entity_store.get_entity(entity.id, user_id=USER_2)
        assert fetched is None

    def test_get_entity_by_name_scoped(self, entity_store: SQLiteEntityStore) -> None:
        entity_store.create_entity("person", "Alice", "user 1 friend", "2026-04-01", user_id=USER_1)
        entity_store.create_entity("person", "Alice", "user 2 friend", "2026-04-01", user_id=USER_2)

        u1_alice = entity_store.get_entity_by_name("Alice", "person", user_id=USER_1)
        u2_alice = entity_store.get_entity_by_name("Alice", "person", user_id=USER_2)

        assert u1_alice is not None
        assert u2_alice is not None
        assert u1_alice.id != u2_alice.id
        assert u1_alice.description == "user 1 friend"
        assert u2_alice.description == "user 2 friend"

    def test_get_entity_by_name_invisible_to_other_user(
        self, entity_store: SQLiteEntityStore
    ) -> None:
        entity_store.create_entity("place", "Vienna", "city", "2026-04-01", user_id=USER_1)
        fetched = entity_store.get_entity_by_name("Vienna", "place", user_id=USER_2)
        assert fetched is None


class TestEntityListIsolation:
    """list_entities and count_entities must be scoped by user_id."""

    def test_list_entities_scoped(self, entity_store: SQLiteEntityStore) -> None:
        entity_store.create_entity("person", "Atlas", "dog", "2026-04-01", user_id=USER_1)
        entity_store.create_entity("person", "Bruno", "cat", "2026-04-01", user_id=USER_1)
        entity_store.create_entity("person", "Charlie", "bird", "2026-04-01", user_id=USER_2)

        u1_entities = entity_store.list_entities(user_id=USER_1)
        u2_entities = entity_store.list_entities(user_id=USER_2)

        assert len(u1_entities) == 2
        assert all(e.user_id == USER_1 for e in u1_entities)
        assert len(u2_entities) == 1
        assert u2_entities[0].canonical_name == "Charlie"

    def test_count_entities_scoped(self, entity_store: SQLiteEntityStore) -> None:
        entity_store.create_entity("person", "Atlas", "", "2026-04-01", user_id=USER_1)
        entity_store.create_entity("place", "Vienna", "", "2026-04-01", user_id=USER_1)
        entity_store.create_entity("person", "Bob", "", "2026-04-01", user_id=USER_2)

        assert entity_store.count_entities(user_id=USER_1) == 2
        assert entity_store.count_entities(user_id=USER_2) == 1
        assert entity_store.count_entities(entity_type="person", user_id=USER_1) == 1

    def test_list_entities_no_user_id_returns_all(
        self, entity_store: SQLiteEntityStore
    ) -> None:
        entity_store.create_entity("person", "Atlas", "", "2026-04-01", user_id=USER_1)
        entity_store.create_entity("person", "Bob", "", "2026-04-01", user_id=USER_2)

        all_entities = entity_store.list_entities(user_id=None)
        assert len(all_entities) == 2


class TestEntityMutationIsolation:
    """delete_entity and update_entity must not cross user boundaries."""

    def test_delete_entity_blocked_for_other_user(
        self, entity_store: SQLiteEntityStore
    ) -> None:
        entity = entity_store.create_entity(
            "person", "Atlas", "a dog", "2026-04-01", user_id=USER_1
        )
        with pytest.raises(ValueError, match="not found"):
            entity_store.delete_entity(entity.id, user_id=USER_2)
        # Entity must still exist for user 1
        assert entity_store.get_entity(entity.id, user_id=USER_1) is not None

    def test_delete_entity_succeeds_for_owner(
        self, entity_store: SQLiteEntityStore
    ) -> None:
        entity = entity_store.create_entity(
            "person", "Atlas", "a dog", "2026-04-01", user_id=USER_1
        )
        entity_store.delete_entity(entity.id, user_id=USER_1)
        assert entity_store.get_entity(entity.id) is None

    def test_update_entity_blocked_for_other_user(
        self, entity_store: SQLiteEntityStore
    ) -> None:
        entity = entity_store.create_entity(
            "person", "Atlas", "a dog", "2026-04-01", user_id=USER_1
        )
        with pytest.raises(ValueError, match="not found"):
            entity_store.update_entity(
                entity.id, description="hacked description", user_id=USER_2
            )
        # Description must remain unchanged
        original = entity_store.get_entity(entity.id, user_id=USER_1)
        assert original is not None
        assert original.description == "a dog"

    def test_update_entity_succeeds_for_owner(
        self, entity_store: SQLiteEntityStore
    ) -> None:
        entity = entity_store.create_entity(
            "person", "Atlas", "a dog", "2026-04-01", user_id=USER_1
        )
        updated = entity_store.update_entity(
            entity.id, description="a very good dog", user_id=USER_1
        )
        assert updated.description == "a very good dog"


# ---- Job Repository Isolation -----------------------------------------------


class TestJobListIsolation:
    """list_jobs must be scoped by user_id."""

    def test_list_jobs_only_shows_own(self, jobs_repo: SQLiteJobRepository) -> None:
        jobs_repo.create("entity_extraction", {"entry_ids": [1]}, user_id=USER_1)
        jobs_repo.create("mood_backfill", {"entry_ids": [2]}, user_id=USER_1)
        jobs_repo.create("entity_extraction", {"entry_ids": [3]}, user_id=USER_2)

        u1_jobs, u1_total = jobs_repo.list_jobs(user_id=USER_1)
        u2_jobs, u2_total = jobs_repo.list_jobs(user_id=USER_2)

        assert u1_total == 2
        assert len(u1_jobs) == 2
        assert all(j.user_id == USER_1 for j in u1_jobs)

        assert u2_total == 1
        assert len(u2_jobs) == 1
        assert u2_jobs[0].user_id == USER_2

    def test_list_jobs_empty_for_user_with_no_jobs(
        self, jobs_repo: SQLiteJobRepository
    ) -> None:
        jobs_repo.create("entity_extraction", {"entry_ids": [1]}, user_id=USER_1)

        u2_jobs, u2_total = jobs_repo.list_jobs(user_id=USER_2)
        assert u2_total == 0
        assert len(u2_jobs) == 0

    def test_list_jobs_no_user_id_returns_all(
        self, jobs_repo: SQLiteJobRepository
    ) -> None:
        jobs_repo.create("entity_extraction", {}, user_id=USER_1)
        jobs_repo.create("mood_backfill", {}, user_id=USER_2)

        all_jobs, total = jobs_repo.list_jobs(user_id=None)
        assert total == 2
        assert len(all_jobs) == 2


class TestJobGetIsolation:
    """get(job_id, user_id) must be scoped by user_id."""

    def test_owner_can_fetch_own_job(self, jobs_repo: SQLiteJobRepository) -> None:
        job = jobs_repo.create("entity_extraction", {}, user_id=USER_1)
        fetched = jobs_repo.get(job.id, user_id=USER_1)
        assert fetched is not None
        assert fetched.id == job.id

    def test_other_user_cannot_fetch_job(self, jobs_repo: SQLiteJobRepository) -> None:
        job = jobs_repo.create("entity_extraction", {}, user_id=USER_1)
        fetched = jobs_repo.get(job.id, user_id=USER_2)
        assert fetched is None

    def test_get_no_user_id_bypasses_filter(
        self, jobs_repo: SQLiteJobRepository
    ) -> None:
        job = jobs_repo.create("entity_extraction", {}, user_id=USER_1)
        fetched = jobs_repo.get(job.id, user_id=None)
        assert fetched is not None


class TestJobFilterIsolation:
    """list_jobs with status/type filters must still respect user_id."""

    def test_list_jobs_with_status_filter_scoped(
        self, jobs_repo: SQLiteJobRepository
    ) -> None:
        job1 = jobs_repo.create("entity_extraction", {}, user_id=USER_1)
        jobs_repo.create("entity_extraction", {}, user_id=USER_2)

        # Move user 1's job to running
        jobs_repo.mark_running(job1.id)

        running_u1, total = jobs_repo.list_jobs(status="running", user_id=USER_1)
        assert total == 1
        assert running_u1[0].id == job1.id

        running_u2, total = jobs_repo.list_jobs(status="running", user_id=USER_2)
        assert total == 0

    def test_list_jobs_with_type_filter_scoped(
        self, jobs_repo: SQLiteJobRepository
    ) -> None:
        jobs_repo.create("entity_extraction", {}, user_id=USER_1)
        jobs_repo.create("mood_backfill", {}, user_id=USER_1)
        jobs_repo.create("entity_extraction", {}, user_id=USER_2)

        ee_u1, total = jobs_repo.list_jobs(job_type="entity_extraction", user_id=USER_1)
        assert total == 1
        assert len(ee_u1) == 1

        ee_u2, total = jobs_repo.list_jobs(job_type="entity_extraction", user_id=USER_2)
        assert total == 1
        assert len(ee_u2) == 1


# ---- Cross-cutting: ensure user_id is stored correctly ----------------------


class TestUserIdPersistence:
    """Verify that user_id is round-tripped correctly through creation and read."""

    def test_entry_user_id_persisted(self, repo: SQLiteEntryRepository) -> None:
        e1 = repo.create_entry("2026-04-01", "photo", "Text", 1, user_id=USER_1)
        e2 = repo.create_entry("2026-04-01", "photo", "Text", 1, user_id=USER_2)
        assert e1.user_id == USER_1
        assert e2.user_id == USER_2

    def test_entity_user_id_persisted(self, entity_store: SQLiteEntityStore) -> None:
        ent1 = entity_store.create_entity("person", "A", "", "2026-04-01", user_id=USER_1)
        ent2 = entity_store.create_entity("person", "B", "", "2026-04-01", user_id=USER_2)
        assert ent1.user_id == USER_1
        assert ent2.user_id == USER_2

    def test_job_user_id_persisted(self, jobs_repo: SQLiteJobRepository) -> None:
        j1 = jobs_repo.create("test_type", {}, user_id=USER_1)
        j2 = jobs_repo.create("test_type", {}, user_id=USER_2)
        assert j1.user_id == USER_1
        assert j2.user_id == USER_2


# ---- W2: cross-user queries and side channels (F7, F11, F12, F13, F22) ------


def _add_scored_entry(
    repo: SQLiteEntryRepository, user_id: int, dimension: str,
) -> int:
    entry = repo.create_entry("2026-04-01", "photo", "Some text", 2, user_id=user_id)
    repo.add_mood_score(entry.id, dimension, 0.5)
    return entry.id


def _dimensions_by_user(conn: sqlite3.Connection) -> set[tuple[int, str]]:
    rows = conn.execute(
        "SELECT e.user_id, m.dimension FROM mood_scores m"
        " JOIN entries e ON e.id = m.entry_id"
    ).fetchall()
    return {(r["user_id"], r["dimension"]) for r in rows}


class _NamedDimension:
    def __init__(self, name: str) -> None:
        self.name = name


class TestMoodPruneIsolation:
    """F7: pruning retired facets touches only the named user's scores."""

    def test_prune_spares_other_users_scores(
        self, repo: SQLiteEntryRepository, conn: sqlite3.Connection,
    ) -> None:
        _add_scored_entry(repo, USER_1, "joy_sadness")
        _add_scored_entry(repo, USER_1, "retired_facet")
        _add_scored_entry(repo, USER_2, "piety")

        pruned = repo.prune_retired_mood_scores(["joy_sadness"], user_id=USER_1)

        assert pruned == 1
        assert _dimensions_by_user(conn) == {(USER_1, "joy_sadness"), (USER_2, "piety")}

    def test_backfill_prune_dry_run_counts_only_that_user(
        self, repo: SQLiteEntryRepository, conn: sqlite3.Connection,
    ) -> None:
        from journal.services.backfill import backfill_mood_scores

        _add_scored_entry(repo, USER_1, "joy_sadness")
        _add_scored_entry(repo, USER_1, "retired_facet")
        _add_scored_entry(repo, USER_2, "piety")
        scoring = type("S", (), {"dimensions": [_NamedDimension("joy_sadness")]})()

        result = backfill_mood_scores(
            repository=repo, mood_scoring=scoring,  # type: ignore[arg-type]
            prune_retired=True, dry_run=True, user_id=USER_1,
        )

        assert result.pruned == 1
        assert len(_dimensions_by_user(conn)) == 3  # dry run deletes nothing

    def test_backfill_prune_without_user_is_refused(
        self, repo: SQLiteEntryRepository, conn: sqlite3.Connection,
    ) -> None:
        """An unscoped prune would delete every other user's facets."""
        from journal.services.backfill import backfill_mood_scores

        _add_scored_entry(repo, USER_2, "piety")
        scoring = type("S", (), {"dimensions": [_NamedDimension("joy_sadness")]})()

        with pytest.raises(ValueError, match="Couldn't prune retired mood scores"):
            backfill_mood_scores(
                repository=repo, mood_scoring=scoring,  # type: ignore[arg-type]
                prune_retired=True,
            )
        assert _dimensions_by_user(conn) == {(USER_2, "piety")}


def _ingestion(
    repo: SQLiteEntryRepository, *, slack_bot_token: str = "",
):  # noqa: ANN202 — test helper
    from unittest.mock import MagicMock

    from journal.models import TranscriptionResult
    from journal.services.chunking import FixedTokenChunker
    from journal.services.ingestion import IngestionService
    from journal.vectorstore.store import InMemoryVectorStore

    transcription = MagicMock()
    transcription.transcribe.return_value = TranscriptionResult(text="A spoken day.")
    embeddings = MagicMock()
    embeddings.embed_texts.side_effect = lambda texts: [[0.1, 0.2] for _ in texts]
    return IngestionService(
        repository=repo,
        vector_store=InMemoryVectorStore(),
        ocr_provider=MagicMock(),
        transcription_provider=transcription,
        embeddings_provider=embeddings,
        chunker=FixedTokenChunker(max_tokens=150, overlap_tokens=40),
        slack_bot_token=slack_bot_token,
        preprocess_images=False,
    )


class TestUploadDedupIsolation:
    """F12: the duplicate-upload check looks only at the uploader's entries."""

    def test_user_2_can_upload_a_file_user_1_holds(
        self, repo: SQLiteEntryRepository,
    ) -> None:
        ingestion = _ingestion(repo)
        ingestion.ingest_voice(b"same bytes", "audio/webm", "2026-04-01", user_id=USER_1)

        entry = ingestion.ingest_voice(
            b"same bytes", "audio/webm", "2026-04-01", user_id=USER_2,
        )

        assert entry.user_id == USER_2

    def test_same_user_reupload_still_refused(
        self, repo: SQLiteEntryRepository,
    ) -> None:
        """Pin: a user re-uploading their own file is still refused."""
        ingestion = _ingestion(repo)
        ingestion.ingest_voice(b"same bytes", "audio/webm", "2026-04-01", user_id=USER_2)

        with pytest.raises(ValueError, match="already been uploaded"):
            ingestion.ingest_voice(
                b"same bytes", "audio/webm", "2026-04-01", user_id=USER_2,
            )


class TestSlackTokenIsolation:
    """F13: the owner's Slack bot token goes only on an admin's download."""

    _SLACK_URL = "https://files.slack.com/files-pri/T0X-F0X/page.jpg"

    def _download_headers(self, repo: SQLiteEntryRepository, user_id: int):  # noqa: ANN202
        from unittest.mock import MagicMock, patch

        from journal.providers.ocr import OCRResult

        ingestion = _ingestion(repo, slack_bot_token="xoxb-owner-token")
        ingestion._ocr.extract.return_value = OCRResult(  # noqa: SLF001
            text="A page of text.", uncertain_spans=[],
        )
        response = MagicMock()
        response.read.return_value = b"image bytes"
        response.headers = {"Content-Type": "image/jpeg"}
        response.__enter__ = lambda s: s
        response.__exit__ = MagicMock(return_value=False)
        with (
            patch("journal.services.ingestion.url_sources._validate_public_url"),
            patch(
                "journal.services.ingestion.url_sources.urlopen",
                return_value=response,
            ) as mock_url,
        ):
            ingestion.ingest_image_from_url(self._SLACK_URL, "2026-04-01", user_id=user_id)
        return mock_url.call_args[0][0]

    def test_non_admin_url_ingest_carries_no_slack_header(
        self, repo: SQLiteEntryRepository,
    ) -> None:
        req = self._download_headers(repo, USER_2)
        assert req.get_header("Authorization") is None

    def test_admin_url_ingest_keeps_slack_header(
        self, repo: SQLiteEntryRepository,
    ) -> None:
        """Pin: the owner (admin) still downloads private Slack files."""
        req = self._download_headers(repo, USER_1)
        assert req.get_header("Authorization") == "Bearer xoxb-owner-token"


def _api_client(
    isolation_factory: ConnectionFactory, *, user_id: int, is_admin: bool,
):  # noqa: ANN202 — yields a ContractTestClient
    from mcp.server.fastmcp import FastMCP

    from journal.api import register_api_routes
    from journal.auth import AuthenticatedUser, _current_user_id
    from journal.config import Config
    from journal.services.query import QueryService
    from journal.services.runtime_settings import RuntimeSettings
    from journal.services.stats import InMemoryStatsCollector
    from journal.vectorstore.store import InMemoryVectorStore
    from tests.contract_check import ContractTestClient

    repo = SQLiteEntryRepository(isolation_factory)
    stats = InMemoryStatsCollector()
    stats.record_query("search", 12.0)
    config = Config(
        anthropic_api_key="a" * 40, openai_api_key="o" * 40,
        journal_author_name="Owner Name",
    )
    services = {
        "query": QueryService(
            repository=repo, vector_store=InMemoryVectorStore(),
            embeddings_provider=None, stats=stats,  # type: ignore[arg-type]
        ),
        "config": config,
        "stats": stats,
        "runtime_settings": RuntimeSettings(isolation_factory, config),
        "db_factory": isolation_factory,
    }

    class _As:
        def __init__(self, app):  # type: ignore[no-untyped-def]
            self.app = app

        async def __call__(self, scope, receive, send):  # type: ignore[no-untyped-def]
            if scope["type"] == "http":
                scope["user"] = AuthenticatedUser(
                    user_id=user_id, email=f"u{user_id}@test.com",
                    display_name=f"User {user_id}", is_admin=is_admin,
                    is_active=True, email_verified=True,
                )
                token = _current_user_id.set(user_id)
                try:
                    await self.app(scope, receive, send)
                finally:
                    _current_user_id.reset(token)
            else:
                await self.app(scope, receive, send)

    mcp = FastMCP("test-isolation")
    register_api_routes(mcp, lambda: services)
    return ContractTestClient(_As(mcp.streamable_http_app()), raise_server_exceptions=False)


class TestHealthStatsIsolation:
    """F11: `/api/health` shows a user their own corpus, never everyone's."""

    def test_health_ingestion_stats_exclude_other_users(
        self, isolation_factory: ConnectionFactory, repo: SQLiteEntryRepository,
    ) -> None:
        for _ in range(3):
            repo.create_entry("2026-04-01", "photo", "Owner text", 2, user_id=USER_1)
        repo.create_entry("2026-04-01", "voice", "User two text", 3, user_id=USER_2)

        with _api_client(isolation_factory, user_id=USER_2, is_admin=False) as client:
            body = client.get("/api/health").json()

        assert body["ingestion"]["total_entries"] == 1
        assert body["ingestion"]["by_source_type"] == {"voice": 1}
        assert body["ingestion"]["row_counts"] == {}

    def test_health_total_chunks_exclude_other_users(
        self, isolation_factory: ConnectionFactory, repo: SQLiteEntryRepository,
    ) -> None:
        owner = repo.create_entry("2026-04-01", "photo", "Owner text", 2, user_id=USER_1)
        mine = repo.create_entry("2026-04-01", "voice", "User two text", 3, user_id=USER_2)
        repo.update_chunk_count(owner.id, 40)
        repo.update_chunk_count(mine.id, 2)

        with _api_client(isolation_factory, user_id=USER_2, is_admin=False) as client:
            body = client.get("/api/health").json()

        assert body["ingestion"]["total_chunks"] == 2

    def test_admin_health_ingestion_stats_are_server_wide(
        self, isolation_factory: ConnectionFactory, repo: SQLiteEntryRepository,
    ) -> None:
        """The admin overview is a server-wide page: its tiles count every user."""
        for _ in range(3):
            repo.create_entry("2026-04-01", "photo", "Owner text", 2, user_id=USER_1)
        repo.create_entry("2026-04-01", "voice", "User two text", 3, user_id=USER_2)

        with _api_client(isolation_factory, user_id=USER_1, is_admin=True) as client:
            body = client.get("/api/health").json()

        assert body["ingestion"]["total_entries"] == 4
        assert body["ingestion"]["row_counts"]["entries"] == 4

    def test_health_query_stats_are_admin_only(
        self, isolation_factory: ConnectionFactory,
    ) -> None:
        with _api_client(isolation_factory, user_id=USER_2, is_admin=False) as client:
            queries = client.get("/api/health").json()["queries"]
        assert queries == {
            "total_queries": 0, "uptime_seconds": 0.0,
            "started_at": None, "by_type": {},
        }

    def test_admin_health_keeps_query_stats(
        self, isolation_factory: ConnectionFactory,
    ) -> None:
        """Pin: the owner's admin overview still sees query latency."""
        with _api_client(isolation_factory, user_id=USER_1, is_admin=True) as client:
            body = client.get("/api/health").json()
        assert body["queries"]["total_queries"] == 1
        assert body["ingestion"]["row_counts"]["entries"] == 0


class TestSettingsIsolation:
    """F22: runtime settings and the author name are for admins only."""

    def test_non_admin_settings_omit_runtime_and_author(
        self, isolation_factory: ConnectionFactory,
    ) -> None:
        with _api_client(isolation_factory, user_id=USER_2, is_admin=False) as client:
            resp = client.get("/api/settings")
        assert resp.status_code == 200
        body = resp.json()
        assert body["runtime"] == []
        assert "journal_author_name" not in body["features"]
        assert "Owner Name" not in resp.text
        # Feature flags the webapp reads for every user stay.
        assert set(body["features"]) >= {"mood_scoring", "strava_enabled"}

    def test_admin_settings_include_runtime_and_author(
        self, isolation_factory: ConnectionFactory,
    ) -> None:
        """Pin: the admin pages still get everything."""
        with _api_client(isolation_factory, user_id=USER_1, is_admin=True) as client:
            body = client.get("/api/settings").json()
        assert body["runtime"]
        assert body["features"]["journal_author_name"] == "Owner Name"

    def test_non_admin_cannot_read_runtime_settings_route(
        self, isolation_factory: ConnectionFactory,
    ) -> None:
        with _api_client(isolation_factory, user_id=USER_2, is_admin=False) as client:
            resp = client.get("/api/settings/runtime")
        assert resp.status_code == 403
        assert resp.json() == {"error": "Admin access required"}
