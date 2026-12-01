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
