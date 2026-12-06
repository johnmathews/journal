"""``journal demo set-corpus`` and ``journal demo run-now`` (W16)."""

from __future__ import annotations

import io
import json
import sys
import urllib.error
from typing import TYPE_CHECKING, Any

import pytest

from journal.cli import main
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SQLiteUserRepository:
    db_path = tmp_path / "cli_demo.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("MCP_PORT", "8400")
    factory = ConnectionFactory(db_path)
    run_migrations(factory.get())
    return SQLiteUserRepository(factory)


def _run(*args: str) -> None:
    sys.argv = ["journal", "demo", *args]
    main()


def test_set_corpus_names_the_diary(
    repo: SQLiteUserRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    user = repo.create_user("pepys@demo.example", "Samuel Pepys")
    repo.update_user(user.id, is_demo=True)
    _run("set-corpus", "--user-id", str(user.id), "pepys")
    assert repo.get_preferences(user.id)["demo_corpus"] == "pepys"
    assert "pepys diary" in capsys.readouterr().out


def test_set_corpus_refuses_a_normal_account(
    repo: SQLiteUserRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    user = repo.create_user("owner@example.com", "Owner")
    with pytest.raises(SystemExit) as exc:
        _run("set-corpus", "--user-id", str(user.id), "dorothy")
    assert exc.value.code == 1
    assert "demo_corpus" not in repo.get_preferences(user.id)
    assert "set-demo" in capsys.readouterr().err


class _Resp(io.BytesIO):
    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *a: object) -> None:
        return None


def test_run_now_posts_to_the_running_server(
    repo: SQLiteUserRepository,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sent: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: float) -> _Resp:
        sent["url"] = request.full_url
        sent["auth"] = request.get_header("Authorization")
        sent["body"] = json.loads(request.data)
        return _Resp(b'{"user_id": 5, "queued": true}')

    monkeypatch.setenv("JOURNAL_API_KEY", "jk_admin")
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    _run("run-now", "--user-id", "5")
    assert sent == {
        "url": "http://127.0.0.1:8400/api/admin/demo/run-now",
        "auth": "Bearer jk_admin",
        "body": {"user_id": 5},
    }
    assert "Queued a maintenance cycle for user 5" in capsys.readouterr().out


def test_run_now_reports_the_servers_refusal(
    repo: SQLiteUserRepository,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(request: Any, timeout: float) -> _Resp:
        raise urllib.error.HTTPError(
            request.full_url, 409, "Conflict", {},  # type: ignore[arg-type]
            io.BytesIO(b'{"message": "A cycle for user 5 is already queued or running."}'),
        )

    monkeypatch.setenv("JOURNAL_API_KEY", "jk_admin")
    monkeypatch.setattr("urllib.request.urlopen", refuse)
    with pytest.raises(SystemExit):
        _run("run-now", "--user-id", "5")
    assert "(409): A cycle for user 5 is already queued" in capsys.readouterr().err


def test_run_now_needs_an_api_key(
    repo: SQLiteUserRepository,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("JOURNAL_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        _run("run-now", "--user-id", "5")
    assert "JOURNAL_API_KEY" in capsys.readouterr().err


# ── rebuild-entities ──────────────────────────────────────────────────


class _FakeExtraction:
    """Stands in for EntityExtractionService: each entry yields one
    'Sir William Coventry' mention, or raises for ``fail_on``."""

    def __init__(self, db_path: Path, fail_on: int | None = None) -> None:
        from journal.entitystore.store import SQLiteEntityStore

        self.store = SQLiteEntityStore(ConnectionFactory(db_path))
        self.fail_on = fail_on
        self.seen: list[int] = []

    def extract_from_entry(self, entry_id: int) -> Any:
        self.seen.append(entry_id)
        if entry_id == self.fail_on:
            raise RuntimeError("model refused")
        entity = self.store.get_entity_by_name("Sir William Coventry", "person", user_id=4)
        if entity is None:
            entity = self.store.create_entity(
                "person", "Sir William Coventry", "", "1665-01-02", user_id=4
            )
        self.store.create_mention(
            entity_id=entity.id, entry_id=entry_id, quote="Sir W. Coventry",
            confidence=0.9, extraction_run_id="r",
        )
        self.store.mark_entry_extracted(entry_id)
        return None


@pytest.fixture
def pepys_db(
    repo: SQLiteUserRepository, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, list[int], int]:
    """User 4 is the Pepys demo with two entries, a 'Sir' magnet entity,
    a seed storyline on it, and a snapshot. Returns (db, entries, storyline)."""
    from journal.cli import entities as cli_entities
    from journal.db.repository import SQLiteEntryRepository
    from journal.db.storyline_repository import SQLiteStorylineRepository
    from journal.entitystore.store import SQLiteEntityStore
    from journal.services.demo.snapshot import Snapshot, SnapshotStore
    from journal.vectorstore.store import InMemoryVectorStore

    db_path = tmp_path / "cli_demo.db"
    factory = ConnectionFactory(db_path)
    conn = factory.get()
    conn.execute(
        "INSERT INTO users (id, email, display_name, email_verified, is_demo)"
        " VALUES (4, 'pepys@demo.example', 'pepys', 1, 1)"
    )
    conn.execute(
        "INSERT INTO user_preferences (user_id, key, value) VALUES (4, 'demo_corpus', ?)",
        (json.dumps("pepys"),),
    )
    conn.commit()
    entries = SQLiteEntryRepository(factory)
    store = SQLiteEntityStore(factory)
    ids = [
        entries.create_entry(d, "imported_text_file", "Sir W. Coventry came.", 4, user_id=4).id
        for d in ("1665-01-02", "1665-01-03")
    ]
    sir = store.create_entity("person", "Sir", "", "1665-01-02", user_id=4)
    for eid in ids:
        store.create_mention(
            entity_id=sir.id, entry_id=eid, quote="Sir W. Coventry", confidence=0.9,
            extraction_run_id="old",
        )
        store.mark_entry_extracted(eid)
    storyline = SQLiteStorylineRepository(factory).create_storyline(
        user_id=4, entity_ids=[sir.id], name="The Navy Office"
    )
    snaps = tmp_path / "snaps"
    SnapshotStore(snaps).save(Snapshot(user_id=4, taken_at="2026-12-05T02:00:00Z"))
    monkeypatch.setenv("DEMO_SNAPSHOT_DIR", str(snaps))
    monkeypatch.setattr(cli_entities, "ChromaVectorStore", lambda **_: InMemoryVectorStore())
    return db_path, ids, storyline.id


def _names(db_path: Path) -> list[str]:
    c = ConnectionFactory(db_path).get()
    return sorted(r[0] for r in c.execute("SELECT canonical_name FROM entities WHERE user_id = 4"))


def test_rebuild_dry_run_changes_nothing(
    pepys_db: tuple[Path, list[int], int], capsys: pytest.CaptureFixture[str]
) -> None:
    db_path, _, _ = pepys_db
    _run("rebuild-entities", "--user-id", "4")
    out = capsys.readouterr().out
    assert "1 entities, 2 mentions, 2 entries" in out
    assert "Dry run" in out
    assert _names(db_path) == ["Sir"]


def test_rebuild_apply_re_extracts_reanchors_and_resnapshots(
    pepys_db: tuple[Path, list[int], int],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from journal.cli import demo as cli_demo
    from journal.db.storyline_repository import SQLiteStorylineRepository
    from journal.services.demo.snapshot import SnapshotStore

    db_path, ids, storyline_id = pepys_db
    fake = _FakeExtraction(db_path)
    monkeypatch.setattr(cli_demo, "build_services", lambda _config: (None, None, fake))

    _run("rebuild-entities", "--user-id", "4", "--apply")

    assert fake.seen == ids
    assert _names(db_path) == ["Sir William Coventry"]
    factory = ConnectionFactory(db_path)
    [coventry] = [
        r[0] for r in factory.get().execute("SELECT id FROM entities WHERE user_id = 4")
    ]
    assert SQLiteStorylineRepository(factory).list_anchors(storyline_id) == [coventry]
    out = capsys.readouterr().out
    assert "new demo snapshot for user 4" in out
    saved = SnapshotStore(db_path.parent / "snaps").load(4)
    assert saved is not None
    table = saved.tables["entities"]
    col = table.columns.index("canonical_name")
    assert [row[col] for row in table.rows] == ["Sir William Coventry"]


def test_rebuild_keeps_going_past_a_failed_entry(
    pepys_db: tuple[Path, list[int], int],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from journal.cli import demo as cli_demo

    db_path, ids, _ = pepys_db
    fake = _FakeExtraction(db_path, fail_on=ids[0])
    monkeypatch.setattr(cli_demo, "build_services", lambda _config: (None, None, fake))

    _run("rebuild-entities", "--user-id", "4", "--apply")

    assert fake.seen == ids
    out = capsys.readouterr().out
    assert f"Failed: entry {ids[0]}" in out
    assert "--resume" in out


def test_rebuild_resume_extracts_only_stale_entries_without_wiping(
    pepys_db: tuple[Path, list[int], int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from journal.cli import demo as cli_demo

    db_path, ids, _ = pepys_db
    conn = ConnectionFactory(db_path).get()
    conn.execute("UPDATE entries SET entity_extraction_stale = 1 WHERE id = ?", (ids[1],))
    conn.commit()
    fake = _FakeExtraction(db_path)
    monkeypatch.setattr(cli_demo, "build_services", lambda _config: (None, None, fake))

    _run("rebuild-entities", "--user-id", "4", "--resume")

    assert fake.seen == [ids[1]]
    assert _names(db_path) == ["Sir", "Sir William Coventry"]


def test_rebuild_refuses_a_normal_account(
    repo: SQLiteUserRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        _run("rebuild-entities", "--user-id", "1", "--apply")
    assert exc.value.code == 1
    assert "not a demo account" in capsys.readouterr().err
