"""``journal users set-demo``: mark an account as a shared demo login (W4)."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest

from journal.cli import main
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def users_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SQLiteUserRepository:
    db_path = tmp_path / "cli_users.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    factory = ConnectionFactory(db_path)
    run_migrations(factory.get())
    return SQLiteUserRepository(factory)


def _run(*args: str) -> None:
    sys.argv = ["journal", "users", *args]
    main()


def test_set_demo_marks_and_unmarks_a_user(
    users_env: SQLiteUserRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    user = users_env.create_user("pepys@demo.example", "Samuel Pepys")

    _run("set-demo", "--user-id", str(user.id))
    assert users_env.get_user_by_id(user.id).is_demo is True  # type: ignore[union-attr]
    assert "is now a demo account" in capsys.readouterr().out

    _run("set-demo", "--user-id", str(user.id), "--off")
    assert users_env.get_user_by_id(user.id).is_demo is False  # type: ignore[union-attr]
    assert "is no longer a demo account" in capsys.readouterr().out


def test_set_demo_refuses_an_admin(
    users_env: SQLiteUserRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    admin = users_env.create_user("owner@example.com", "Owner", is_admin=True)
    with pytest.raises(SystemExit) as exc:
        _run("set-demo", "--user-id", str(admin.id))
    assert exc.value.code == 1
    assert users_env.get_user_by_id(admin.id).is_demo is False  # type: ignore[union-attr]
    assert "admin" in capsys.readouterr().err


def test_set_demo_unknown_user_exits_nonzero(
    users_env: SQLiteUserRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        _run("set-demo", "--user-id", "999")
    assert exc.value.code == 1
    assert "No user 999" in capsys.readouterr().err


# ── set-pronouns (W11): the narrator's pronouns for an account ──


def test_set_pronouns_stores_the_preference(
    users_env: SQLiteUserRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    user = users_env.create_user("dorothy@demo.example", "Dorothy Wordsworth")
    users_env.update_user(user.id, is_demo=True)

    _run("set-pronouns", "--user-id", str(user.id), "she")
    assert users_env.get_preference(user.id, "author_pronouns") == "she"
    assert "she" in capsys.readouterr().out


def test_set_pronouns_rejects_other_values(users_env: SQLiteUserRepository) -> None:
    user = users_env.create_user("a@example.com", "A")
    with pytest.raises(SystemExit) as exc:
        _run("set-pronouns", "--user-id", str(user.id), "xe")
    assert exc.value.code == 2  # argparse refuses the choice
    assert users_env.get_preference(user.id, "author_pronouns") is None


def test_set_pronouns_unknown_user_exits_nonzero(
    users_env: SQLiteUserRepository, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        _run("set-pronouns", "--user-id", "999", "he")
    assert exc.value.code == 1
    assert "No user 999" in capsys.readouterr().err
