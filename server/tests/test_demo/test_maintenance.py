"""The demo account's nightly cycle: restore, publish, snapshot (W16).

Acceptance (plan W16): a cycle (a) undoes a visitor's edit, deletion, new
entry, chat and storyline; (b) publishes exactly the due entries once each
across two runs and a simulated restart; (c) never touches another user's
rows or vectors; (d) keeps the account closed (503) while it runs.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from journal.db.conversation_repository import SQLiteConversationRepository
from journal.db.jobs_repository import SQLiteJobRepository
from journal.db.repository import SQLiteEntryRepository
from journal.db.storyline_repository import SQLiteStorylineRepository
from journal.services.chunking import FixedTokenChunker
from journal.services.demo.feed import FEED_START, due_entries, entry_for, gap_after
from journal.services.demo.gate import DemoRefreshGate
from journal.services.demo.maintenance import DemoMaintenance, MaintenanceSettings
from journal.services.demo.snapshot import SNAPSHOT_TABLES, SnapshotStore
from journal.services.ingestion import IngestionService
from journal.vectorstore.store import InMemoryVectorStore

if TYPE_CHECKING:
    import sqlite3
    from pathlib import Path

    from journal.db.factory import ConnectionFactory

OWNER, PEPYS, DOROTHY = 1, 2, 3
DAY_10 = datetime(2026, 1, 10, 3, 0)


class FakeRunner:
    """Finished follow-up jobs: rows in the jobs table, and their effects
    (an entry's extraction no longer stale, a mood score)."""

    def __init__(self, factory: ConnectionFactory) -> None:
        self.factory = factory
        self.jobs = SQLiteJobRepository(factory)
        self.submitted: list[tuple[str, int | None]] = []
        self.refuse: set[str] = set()

    def _job(self, kind: str, params: dict[str, Any], user_id: int | None) -> Any:
        if kind in self.refuse:
            raise RuntimeError(f"{kind} queue down")
        job = self.jobs.create(kind, params, user_id=user_id)
        self.jobs.mark_succeeded(job.id, {})
        self.submitted.append((kind, user_id))
        return job

    def _write(self, sql: str, args: tuple[Any, ...]) -> None:
        conn = self.factory.get()
        conn.execute(sql, args)
        conn.commit()

    def submit_mood_score_entry(self, entry_id: int, *, user_id: int, **_: Any) -> Any:
        job = self._job("mood_score_entry", {"entry_id": entry_id}, user_id)
        self._write(
            "INSERT INTO mood_scores (entry_id, dimension, score) VALUES (?, 'overall', 0.5)",
            (entry_id,),
        )
        return job

    def submit_mood_backfill(self, params: dict[str, Any], *, user_id: int) -> Any:
        job = self._job("mood_backfill", params, user_id)
        self._write(
            "INSERT INTO mood_scores (entry_id, dimension, score) SELECT id, 'overall', 0.5"
            " FROM entries e WHERE user_id = ? AND NOT EXISTS"
            " (SELECT 1 FROM mood_scores m WHERE m.entry_id = e.id)",
            (user_id,),
        )
        return job

    def submit_entity_extraction(
        self, params: dict[str, Any], *, user_id: int | None = None
    ) -> Any:
        job = self._job("entity_extraction", params, user_id)
        if "entry_id" in params:
            self._write(
                "UPDATE entries SET entity_extraction_stale = 0 WHERE id = ?",
                (params["entry_id"],),
            )
        elif params.get("stale_only"):
            self._write(
                "UPDATE entries SET entity_extraction_stale = 0 WHERE user_id = ?",
                (user_id,),
            )
        return job


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class World:
    def __init__(self, factory: ConnectionFactory, tmp_path: Path) -> None:
        self.factory = factory
        self.conn: sqlite3.Connection = factory.get()
        for uid, email, demo, corpus in [
            (OWNER, "owner@example.com", 0, None),
            (PEPYS, "pepys@demo.example", 1, "pepys"),
            (DOROTHY, "dorothy@demo.example", 1, "dorothy"),
        ]:
            # Migrations seed user 1 (the owner); add the rest.
            self.conn.execute(
                "INSERT OR IGNORE INTO users (id, email, display_name, email_verified)"
                " VALUES (?, ?, ?, 1)",
                (uid, email, email.split("@")[0]),
            )
            self.conn.execute("UPDATE users SET is_demo = ? WHERE id = ?", (demo, uid))
            if corpus:
                self.conn.execute(
                    "INSERT INTO user_preferences (user_id, key, value) VALUES (?, ?, ?)",
                    (uid, "demo_corpus", json.dumps(corpus)),
                )
        self.conn.commit()
        self.vectors = InMemoryVectorStore()
        embeddings = MagicMock()
        # Float32-exact, like ChromaDB's own storage, so a snapshot round
        # trip compares equal.
        embeddings.embed_texts.side_effect = lambda texts: [[0.5, 0.25, 0.125] for _ in texts]
        self.entries = SQLiteEntryRepository(factory)
        self.ingestion = IngestionService(
            repository=self.entries,
            vector_store=self.vectors,
            ocr_provider=MagicMock(),
            transcription_provider=MagicMock(),
            embeddings_provider=embeddings,
            chunker=FixedTokenChunker(max_tokens=150, overlap_tokens=40),
            preprocess_images=False,
        )
        self.runner = FakeRunner(factory)
        self.gate = DemoRefreshGate()
        self.store = SnapshotStore(tmp_path / "snapshots")
        self.clock = Clock(DAY_10)
        self.changed: list[int] = []

    def maintenance(self, **kwargs: Any) -> DemoMaintenance:
        settings = kwargs.pop(
            "settings", MaintenanceSettings(publish_interval_s=0, job_poll_s=0.01)
        )
        return DemoMaintenance(
            connection=self.factory.get,
            vector_store=self.vectors,
            ingestion=self.ingestion,
            job_runner=self.runner,  # type: ignore[arg-type]
            config=SimpleNamespace(enable_mood_scoring=True),  # type: ignore[arg-type]
            gate=self.gate,
            store=self.store,
            on_data_changed=self.changed.append,
            settings=settings,
            clock=self.clock,
            **kwargs,
        )

    def dump(self, user_id: int) -> dict[str, Any]:
        """Every restored row of the user, plus their chunk vectors."""
        out: dict[str, Any] = {}
        for spec in SNAPSHOT_TABLES:
            rows = self.conn.execute(
                f"SELECT * FROM {spec.name} WHERE {spec.where} ORDER BY 1, 2",
                {"uid": user_id},
            ).fetchall()
            out[spec.name] = [tuple(r) for r in rows]
        out["vectors"] = sorted(
            (c.id, c.document, tuple(c.embedding)) for c in self.vectors.export_user_chunks(user_id)
        )
        return out

    def pepys_dates(self) -> list[str]:
        return [
            r[0]
            for r in self.conn.execute(
                "SELECT entry_date FROM entries WHERE user_id = ? ORDER BY entry_date",
                (PEPYS,),
            )
        ]


def expected_dates(corpus: str, today: date) -> list[str]:
    out = []
    day = FEED_START
    while day <= today:
        if entry_for(corpus, day) is not None:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


@pytest.fixture
def world(factory: ConnectionFactory, tmp_path: Path) -> World:
    return World(factory, tmp_path)


def _owner_data(w: World) -> None:
    """The owner's own journal: an entry with vectors and a preference."""
    w.ingestion.ingest_text("The owner's private day.", "2026-01-05", user_id=OWNER)
    w.conn.execute(
        "INSERT INTO user_preferences (user_id, key, value) VALUES (?, 'accent', '\"teal\"')",
        (OWNER,),
    )
    w.conn.commit()


# ── (b) publishing ────────────────────────────────────────────────────


def test_first_cycle_backfills_every_due_entry_and_writes_a_snapshot(world: World) -> None:
    result = world.maintenance().run_cycle(PEPYS)

    want = expected_dates("pepys", DAY_10.date())
    assert result.status == "done"
    assert result.restored is False
    assert result.published == want
    assert world.pepys_dates() == want
    ledger = world.conn.execute(
        "SELECT target_date, source_key FROM demo_feed_ledger WHERE user_id = ?"
        " ORDER BY target_date",
        (PEPYS,),
    ).fetchall()
    assert [r[0] for r in ledger] == want
    assert ledger[0][1].startswith("pepys:1664-12-")
    assert world.store.exists(PEPYS)
    kinds = {k for k, uid in world.runner.submitted if uid == PEPYS}
    assert kinds == {"mood_score_entry", "entity_extraction"}
    source = world.conn.execute(
        "SELECT DISTINCT source_type FROM entries WHERE user_id = ?", (PEPYS,)
    ).fetchall()
    assert [r[0] for r in source] == ["imported_text_file"]


def test_each_due_day_is_published_once_across_runs_and_a_restart(world: World) -> None:
    world.maintenance().run_cycle(PEPYS)
    again = world.maintenance().run_cycle(PEPYS)
    assert again.published == []
    assert again.restored is True

    world.clock.now = DAY_10 + timedelta(days=2)
    restarted = world.maintenance()  # a new process: nothing carried in memory
    result = restarted.run_cycle(PEPYS)
    assert result.published == ["2026-01-11", "2026-01-12"]
    dates = world.pepys_dates()
    assert dates == expected_dates("pepys", date(2026, 1, 12))
    assert len(dates) == len(set(dates))


def test_a_cycle_that_crashes_after_publishing_is_redone_cleanly(world: World) -> None:
    world.maintenance().run_cycle(PEPYS)
    world.clock.now = DAY_10 + timedelta(days=2)

    real = world.ingestion.ingest_text
    calls = {"n": 0}

    def crash_on_second(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("process killed")
        return real(*args, **kwargs)

    world.ingestion.ingest_text = crash_on_second  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        world.maintenance().run_cycle(PEPYS)
    assert world.gate.is_closed(PEPYS) is False
    assert "2026-01-11" in world.pepys_dates()  # published, but not snapshotted

    world.ingestion.ingest_text = real  # type: ignore[method-assign]
    result = world.maintenance().run_cycle(PEPYS)
    assert result.published == ["2026-01-11", "2026-01-12"]
    dates = world.pepys_dates()
    assert dates == expected_dates("pepys", date(2026, 1, 12))
    assert len(dates) == len(set(dates))


# ── (a) visitor changes vanish ────────────────────────────────────────


def test_cycle_undoes_every_kind_of_visitor_change(world: World) -> None:
    world.maintenance().run_cycle(PEPYS)
    before = world.dump(PEPYS)
    world.changed.clear()
    first, second = (e.id for e in world.entries.list_entries(user_id=PEPYS, limit=2))

    # A day of visitors.
    world.entries.update_final_text(first, "Scribbled over by a visitor.", 5, 1)
    world.entries.delete_entry(second)
    world.vectors.delete_entry(second)
    world.ingestion.ingest_text("A visitor's own entry.", "2026-01-09", user_id=PEPYS)
    SQLiteConversationRepository(world.factory).create(
        PEPYS, "Who is my Lord?", [{"role": "user", "content": "Who is my Lord?"}]
    )
    world.conn.execute(
        "INSERT INTO entities (user_id, entity_type, canonical_name) VALUES (?, 'person', 'X')",
        (PEPYS,),
    )
    entity_id = world.conn.execute("SELECT max(id) FROM entities").fetchone()[0]
    world.conn.commit()
    SQLiteStorylineRepository(world.factory).create_storyline(
        user_id=PEPYS, entity_ids=[entity_id], name="A visitor's storyline"
    )
    world.conn.execute(
        "INSERT OR REPLACE INTO user_preferences (user_id, key, value)"
        " VALUES (?, 'accent', '\"rose\"')",
        (PEPYS,),
    )
    world.conn.commit()
    world.runner._job("entity_extraction", {}, PEPYS)
    assert world.dump(PEPYS) != before

    result = world.maintenance().run_cycle(PEPYS)

    assert result.restored is True
    assert world.changed == [PEPYS]
    assert world.dump(PEPYS) == before
    fts = world.conn.execute(
        "SELECT COUNT(*) FROM entries_fts WHERE entries_fts MATCH 'visitor'"
    ).fetchone()[0]
    assert fts == 0


def test_restore_keeps_preferences_the_operator_set(world: World) -> None:
    world.maintenance().run_cycle(PEPYS)
    world.conn.execute(
        "INSERT INTO user_preferences (user_id, key, value)"
        " VALUES (?, 'author_pronouns', '\"he\"')",
        (PEPYS,),
    )
    world.conn.commit()
    world.maintenance().run_cycle(PEPYS)
    row = world.conn.execute(
        "SELECT value FROM user_preferences WHERE user_id = ? AND key = 'author_pronouns'",
        (PEPYS,),
    ).fetchone()
    assert row is not None and json.loads(row[0]) == "he"


# ── (c) nobody else is touched ────────────────────────────────────────


def test_cycles_never_touch_another_users_rows_or_vectors(world: World) -> None:
    _owner_data(world)
    world.maintenance().run_cycle(DOROTHY)
    owner_before = world.dump(OWNER)
    dorothy_before = world.dump(DOROTHY)

    world.maintenance().run_cycle(PEPYS)
    world.ingestion.ingest_text("A visitor in Pepys.", "2026-01-09", user_id=PEPYS)
    world.maintenance().run_cycle(PEPYS)

    assert world.dump(OWNER) == owner_before
    assert world.dump(DOROTHY) == dorothy_before
    assert owner_before["entries"] and owner_before["vectors"]


def test_a_non_demo_account_is_refused(world: World) -> None:
    _owner_data(world)
    before = world.dump(OWNER)
    world.conn.execute(
        "INSERT INTO user_preferences (user_id, key, value) VALUES (?, 'demo_corpus', '\"pepys\"')",
        (OWNER,),
    )
    world.conn.commit()
    result = world.maintenance().run_cycle(OWNER)
    assert result.status == "skipped"
    assert world.dump(OWNER) == before
    assert world.gate.is_closed(OWNER) is False


def test_an_account_without_a_corpus_is_skipped(world: World) -> None:
    world.conn.execute("DELETE FROM user_preferences WHERE user_id = ?", (PEPYS,))
    world.conn.commit()
    result = world.maintenance().run_cycle(PEPYS)
    assert (result.status, result.reason) == ("skipped", "no demo_corpus preference")
    assert world.pepys_dates() == []


# ── (d) the window ────────────────────────────────────────────────────


class RecordingSeeder:
    def __init__(self, gate: DemoRefreshGate) -> None:
        self.gate = gate
        self.closed_during: list[bool] = []

    def sync_context_files(self, user_id: int, corpus: str) -> None:
        self.closed_during.append(self.gate.is_closed(user_id))

    def ensure_storylines(self, user_id: int, corpus: str) -> int:
        self.closed_during.append(self.gate.is_closed(user_id))
        return 0


def test_account_is_closed_for_the_whole_cycle_and_reopened_after(world: World) -> None:
    seeder = RecordingSeeder(world.gate)
    world.maintenance(seeder=seeder).run_cycle(PEPYS)
    assert seeder.closed_during == [True, True]
    assert world.gate.is_closed(PEPYS) is False


def test_cycle_aborts_without_a_snapshot_when_jobs_never_finish(world: World) -> None:
    job = world.runner.jobs.create("entity_extraction", {}, user_id=PEPYS)
    world.runner.jobs.mark_running(job.id)
    m = world.maintenance(
        settings=MaintenanceSettings(publish_interval_s=0, job_poll_s=0.01, job_timeout_s=0.05)
    )
    result = m.run_cycle(PEPYS)
    assert (result.status, result.reason) == ("aborted", "jobs still running before the restore")
    assert result.published == []
    assert not world.store.exists(PEPYS)
    assert world.gate.is_closed(PEPYS) is False


def test_cycle_waits_for_requests_already_running(world: World) -> None:
    assert world.gate.try_enter(PEPYS)
    m = world.maintenance(
        settings=MaintenanceSettings(publish_interval_s=0, job_poll_s=0.01, drain_timeout_s=0.05)
    )
    result = m.run_cycle(PEPYS)
    assert (result.status, result.reason) == ("aborted", "visitor requests still running")
    world.gate.leave(PEPYS)


class SlowRunner(FakeRunner):
    """Follow-up jobs stay running for a moment, like real ones."""

    def __init__(self, factory: ConnectionFactory) -> None:
        super().__init__(factory)
        self.timers: list[threading.Timer] = []

    def _job(self, kind: str, params: dict[str, Any], user_id: int | None) -> Any:
        job = self.jobs.create(kind, params, user_id=user_id)
        self.jobs.mark_running(job.id)
        timer = threading.Timer(0.1, self.jobs.mark_succeeded, (job.id, {}))
        self.timers.append(timer)
        timer.start()
        return job


def test_each_entry_waits_for_its_jobs_before_the_next_and_the_snapshot(
    world: World,
) -> None:
    runner = SlowRunner(world.factory)
    world.runner = runner
    m = world.maintenance()
    active_at_publish: list[int] = []
    real = world.ingestion.ingest_text

    def recording(*args: Any, **kwargs: Any) -> Any:
        active_at_publish.append(m.active_job_count(PEPYS))
        return real(*args, **kwargs)

    world.ingestion.ingest_text = recording  # type: ignore[method-assign]
    world.clock.now = datetime(2026, 1, 3, 3, 0)
    try:
        result = m.run_cycle(PEPYS)
    finally:
        for t in runner.timers:
            t.join()
    assert len(result.published) == 3
    assert active_at_publish == [0, 0, 0]
    snap = world.store.load(PEPYS)
    assert snap is not None
    jobs = snap.tables["jobs"]
    statuses = {row[jobs.columns.index("status")] for row in jobs.rows}
    assert statuses == {"succeeded"}


def test_feed_start_setting_shortens_the_history(world: World) -> None:
    m = world.maintenance(
        settings=MaintenanceSettings(
            publish_interval_s=0, job_poll_s=0.01, feed_start=date(2026, 1, 8)
        )
    )
    result = m.run_cycle(PEPYS)
    want = [d for d in expected_dates("pepys", DAY_10.date()) if d >= "2026-01-08"]
    assert result.published == want


def _every(days: int, **kwargs: Any) -> MaintenanceSettings:
    return MaintenanceSettings(
        publish_interval_s=0, job_poll_s=0.01, feed_every_days=days, **kwargs
    )


def _gaps(days: list[date]) -> list[int]:
    return [(b - a).days for a, b in zip(days, days[1:], strict=False)]


def test_gap_varies_around_the_setting_and_never_averages_less() -> None:
    """The gap sets the cost, so its average must not drop below the setting."""
    days = [FEED_START + timedelta(days=n) for n in range(1500)]
    for corpus in ("pepys", "dorothy"):
        gaps = [gap_after(corpus, d, 5) for d in days]
        assert set(gaps) == {3, 4, 5, 6, 7, 8}
        assert sum(gaps) / len(gaps) >= 5
        assert gaps == [gap_after(corpus, d, 5) for d in days]  # the same every night
    pepys = [gap_after("pepys", d, 5) for d in days]
    assert pepys != [gap_after("dorothy", d, 5) for d in days]


def test_a_gap_of_one_day_is_exactly_daily() -> None:
    days = [FEED_START + timedelta(days=n) for n in range(100)]
    assert {gap_after("pepys", d, 1) for d in days} == {1}


def test_feed_every_days_publishes_one_entry_per_gap(world: World) -> None:
    """A diary already filled daily gets its next entry when the gap ends, not
    the days between, and the nights without an entry still reset the account."""
    world.maintenance().run_cycle(PEPYS)  # daily up to 10 January
    first = date(2026, 1, 10) + timedelta(days=gap_after("pepys", date(2026, 1, 10), 5))
    second = first + timedelta(days=gap_after("pepys", first, 5))
    m = world.maintenance(settings=_every(5))
    published: list[str] = []
    day = date(2026, 1, 11)
    while day <= second:
        world.clock.now = datetime(day.year, day.month, day.day, 3, 0)
        world.runner.submitted.clear()
        result = m.run_cycle(PEPYS)
        assert result.status == "done"
        assert result.restored is True
        if result.published:
            assert result.published == [day.isoformat()]  # dated the day it appears
            published += result.published
        else:
            assert world.runner.submitted == []  # a reset night costs nothing
        day += timedelta(days=1)
    assert published == [first.isoformat(), second.isoformat()]


def test_published_entries_are_not_evenly_spaced(world: World) -> None:
    due = due_entries(world.conn, PEPYS, "pepys", date(2026, 12, 31), every_days=5)
    gaps = _gaps([e.target_date for e in due])
    assert min(gaps) >= 3
    assert len(set(gaps)) >= 5


def test_feed_every_days_applies_to_the_backfill(world: World) -> None:
    world.clock.now = datetime(2026, 1, 20, 3, 0)
    result = world.maintenance(settings=_every(5)).run_cycle(PEPYS)
    days = [date.fromisoformat(d) for d in result.published]
    assert days[0] == FEED_START
    assert _gaps(days) == [gap_after("pepys", d, 5) for d in days[:-1]]
    assert len(days) >= 3


def test_a_turn_on_a_day_without_an_entry_is_skipped(world: World) -> None:
    """Dorothy skips days: a gap that ends on one waits for the next turn, not
    for her next entry."""
    due = due_entries(world.conn, DOROTHY, "dorothy", date(2026, 12, 31), every_days=5)
    published = {e.target_date for e in due}
    turn, skipped = FEED_START, 0
    while turn <= date(2026, 12, 31):
        has_entry = entry_for("dorothy", turn) is not None
        assert (turn in published) == has_entry
        published.discard(turn)
        skipped += not has_entry
        turn += timedelta(days=gap_after("dorothy", turn, 5))
    assert published == set()
    assert skipped > 0


@pytest.mark.parametrize("corpus", ["pepys", "dorothy"])
def test_varied_gaps_publish_no_more_than_a_fixed_gap(world: World, corpus: str) -> None:
    """Each entry costs paid model calls: varying the dates must not add any."""
    start, end = date(2026, 12, 30), date(2029, 12, 31)
    due = due_entries(world.conn, PEPYS, corpus, end, start=start, every_days=5)
    fixed, day = 0, start
    while day <= end:
        has_entry = entry_for(corpus, day) is not None
        fixed += has_entry
        day += timedelta(days=5 if has_entry else 1)
    assert 0 < len(due) <= fixed


def test_lowering_feed_every_days_does_not_publish_the_skipped_days(world: World) -> None:
    """Going back to daily starts from the latest entry: filling the gaps
    would be a surprise bill."""
    world.maintenance(settings=_every(5)).run_cycle(PEPYS)
    before = world.pepys_dates()
    latest = date.fromisoformat(before[-1])
    assert len(before) < 10 and latest < date(2026, 1, 10)
    result = world.maintenance(settings=_every(1)).run_cycle(PEPYS)
    assert result.published == [
        (latest + timedelta(days=n)).isoformat()
        for n in range(1, (date(2026, 1, 10) - latest).days + 1)
    ]


def test_backfill_is_throttled_between_entries(world: World) -> None:
    world.clock.now = datetime(2026, 1, 2, 3, 0)
    m = world.maintenance(settings=MaintenanceSettings(publish_interval_s=0.2, job_poll_s=0.01))
    started = time.monotonic()
    result = m.run_cycle(PEPYS)
    assert len(result.published) == 2
    assert time.monotonic() - started >= 0.2


# ── Crash and restart safety during the backfill ──────────────────────


def test_an_entry_already_stored_for_its_day_is_adopted_not_duplicated(
    world: World,
) -> None:
    """A crash between storing an entry and recording it in the ledger, during
    the backfill (no snapshot to roll back to), must not publish the day twice."""
    first = entry_for("pepys", FEED_START)
    assert first is not None
    stored = world.ingestion.ingest_text(
        first.text, FEED_START.isoformat(), "imported_text_file", user_id=PEPYS
    )

    world.maintenance().run_cycle(PEPYS)

    rows = world.conn.execute(
        "SELECT id FROM entries WHERE user_id = ? AND entry_date = ?",
        (PEPYS, FEED_START.isoformat()),
    ).fetchall()
    assert [r[0] for r in rows] == [stored.id]
    ledger = world.conn.execute(
        "SELECT entry_id FROM demo_feed_ledger WHERE user_id = ? AND target_date = ?",
        (PEPYS, FEED_START.isoformat()),
    ).fetchone()
    assert ledger[0] == stored.id


def test_a_half_stored_entry_is_replaced_not_adopted(world: World) -> None:
    """An ingest that failed after storing the row (embeddings down) leaves an
    entry with no chunks; the next publish of that day replaces it."""
    first = entry_for("pepys", FEED_START)
    assert first is not None
    broken = world.entries.create_entry(
        FEED_START.isoformat(), "imported_text_file", first.text, 10, user_id=PEPYS
    )

    world.maintenance().run_cycle(PEPYS)

    rows = world.conn.execute(
        "SELECT id, chunk_count FROM entries WHERE user_id = ? AND entry_date = ?",
        (PEPYS, FEED_START.isoformat()),
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] != broken.id and rows[0][1] > 0


def test_entries_whose_jobs_were_lost_get_them_on_the_next_cycle(world: World) -> None:
    """A restart cancels queued follow-ups; the next cycle queues them again."""
    world.runner.refuse = {"mood_score_entry", "entity_extraction", "mood_backfill"}
    world.maintenance().run_cycle(PEPYS)
    world.runner.refuse = set()
    world.runner.submitted.clear()

    world.maintenance().run_cycle(PEPYS)

    assert ("entity_extraction", PEPYS) in world.runner.submitted
    assert ("mood_backfill", PEPYS) in world.runner.submitted
    stale = world.conn.execute(
        "SELECT COUNT(*) FROM entries WHERE user_id = ? AND entity_extraction_stale = 1",
        (PEPYS,),
    ).fetchone()[0]
    assert stale == 0

    world.runner.submitted.clear()
    world.maintenance().run_cycle(PEPYS)
    assert world.runner.submitted == []


# ── Failures, restarts and retries ────────────────────────────────────


class FlakyVectors(InMemoryVectorStore):
    """Fails the vector half of a restore once, between delete and import."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_imports = 0

    def import_chunks(self, chunks: list[Any]) -> None:
        if self.fail_imports:
            self.fail_imports -= 1
            raise ConnectionError("chroma went away")
        super().import_chunks(chunks)


def test_a_cycle_that_fails_after_the_restore_began_is_retried(world: World) -> None:
    flaky = FlakyVectors()
    world.vectors = flaky
    world.ingestion._vector_store = flaky  # type: ignore[attr-defined]
    m = world.maintenance(
        settings=MaintenanceSettings(publish_interval_s=0, job_poll_s=0.01, retry_delay_s=0)
    )
    m.run_cycle(PEPYS)
    good = world.dump(PEPYS)
    world.ingestion.ingest_text("A visitor's own entry.", "2026-01-09", user_id=PEPYS)

    flaky.fail_imports = 1
    with pytest.raises(ConnectionError):
        m.run_cycle(PEPYS)
    assert world.dump(PEPYS)["vectors"] == []  # rows back, vectors gone: broken
    assert world.gate.is_closed(PEPYS) is False

    assert m.queue_retries() == [PEPYS]
    m.drain_requests()
    assert world.dump(PEPYS) == good
    assert m.queue_retries() == []


def test_a_retry_that_cannot_run_waits_for_the_retry_delay(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prod 2026-12-02: a skipped retry leaves the marker as it was, so it must
    not be queued again until ``retry_delay_s`` has passed. Before the fix
    the daemon re-queued it on every pass, logging ~10,000 lines in 30s."""
    started = time.time() - 3600
    world.store.mark_in_progress(PEPYS)  # a backfill stopped mid-way
    os.utime(world.store._marker(PEPYS), (started, started))
    world.conn.execute(
        "DELETE FROM user_preferences WHERE user_id = ? AND key = 'demo_corpus'", (PEPYS,)
    )
    world.conn.commit()
    m = world.maintenance(settings=MaintenanceSettings(retry_delay_s=600))

    assert m.queue_retries() == [PEPYS]
    [result] = m.drain_requests()
    assert result.status == "skipped"
    assert m.queue_retries() == []  # not again straight away

    now = time.time()
    monkeypatch.setattr("journal.services.demo.maintenance.time.time", lambda: now + 601)
    assert m.queue_retries() == [PEPYS]


def test_a_cycle_killed_mid_way_is_resumed_at_startup(world: World) -> None:
    world.maintenance().run_cycle(PEPYS)
    world.maintenance().run_cycle(DOROTHY)
    world.store.mark_in_progress(PEPYS)  # the process died during a cycle

    assert world.maintenance().queue_startup_accounts() == [PEPYS]


def test_a_night_missed_while_the_server_was_down_runs_at_startup(world: World) -> None:
    m = world.maintenance()
    m.run_cycle(PEPYS)
    m.run_cycle(DOROTHY)
    old = (DAY_10 - timedelta(days=1)).timestamp()
    os.utime(world.store.path_for(DOROTHY), (old, old))
    world.clock.now = DAY_10 + timedelta(hours=8)  # 11:00, after the 03:00 run

    assert world.maintenance().queue_startup_accounts() == [DOROTHY]


def test_an_abort_before_the_restore_is_not_retried(world: World) -> None:
    job = world.runner.jobs.create("entity_extraction", {}, user_id=PEPYS)
    world.runner.jobs.mark_running(job.id)
    m = world.maintenance(
        settings=MaintenanceSettings(
            publish_interval_s=0, job_poll_s=0.01, job_timeout_s=0.05, retry_delay_s=0
        )
    )
    assert m.run_cycle(PEPYS).status == "aborted"
    assert m.queue_retries() == []


def test_search_cache_is_cleared_after_a_backfill_without_a_restore(world: World) -> None:
    world.maintenance().run_cycle(PEPYS)
    assert world.changed == [PEPYS]


# ── Requests and the daemon thread ────────────────────────────────────


def test_run_requests_are_deduplicated(world: World) -> None:
    m = world.maintenance()
    assert m.request_run(PEPYS) is True
    assert m.request_run(PEPYS) is False
    results = m.drain_requests()
    assert [r.user_id for r in results] == [PEPYS]


def test_accounts_without_a_snapshot_are_queued_at_start(world: World) -> None:
    m = world.maintenance()
    m.run_cycle(PEPYS)
    assert m.queue_startup_accounts() == [DOROTHY]


def test_daemon_thread_backfills_on_start_and_stops(world: World) -> None:
    m = world.maintenance()
    m.start()
    try:
        deadline = time.monotonic() + 10
        while not (world.store.exists(PEPYS) and world.store.exists(DOROTHY)):
            assert time.monotonic() < deadline, "backfill did not finish"
            time.sleep(0.05)
    finally:
        m.stop()
    assert m.is_running() is False


def test_disabled_service_does_not_start(world: World) -> None:
    m = world.maintenance(enabled=False)
    m.start()
    assert m.is_running() is False
    m.stop()
