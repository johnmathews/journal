"""``journal context import``: copy a directory of context files into an account (W8)."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest

from journal.cli import main
from journal.db.context_file_repository import MAX_FILE_BYTES, SQLiteContextFileRepository
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.services.user_context import UserContextService

if TYPE_CHECKING:
    from pathlib import Path

# The five files on prod, in the shape the old OCR_CONTEXT_DIR held them.
PROD_FILES = {
    "glossary.md": "- **Ritsya** — a name",
    "people.md": "# People\n\n- **Atlas** — a friend\n",
    "places.md": "- Vienna\n- Hampstead Heath",
    "things.md": "- the green notebook",
    "topics.md": "- running\n",
}

# What the old loader sent the model for those files: name order, a heading
# from each file name, contents stripped, blank lines between.
OLD_PROMPT_BLOCK = (
    "# glossary\n\n- **Ritsya** — a name\n\n"
    "# people\n\n# People\n\n- **Atlas** — a friend\n\n"
    "# places\n\n- Vienna\n- Hampstead Heath\n\n"
    "# things\n\n- the green notebook\n\n"
    "# topics\n\n- running"
)


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ConnectionFactory:
    db_path = tmp_path / "cli_context.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.delenv("OCR_CONTEXT_DIR", raising=False)
    factory = ConnectionFactory(db_path)
    run_migrations(factory.get())
    return factory


@pytest.fixture
def owner(env: ConnectionFactory) -> int:
    return SQLiteUserRepository(env).create_user("owner@example.com", "John").id


@pytest.fixture
def prod_dir(tmp_path: Path) -> Path:
    d = tmp_path / "context"
    d.mkdir()
    for name, body in PROD_FILES.items():
        (d / name).write_text(body, encoding="utf-8")
    (d / "README.md").write_text("How these files work.", encoding="utf-8")
    (d / "notes.txt").write_text("not markdown", encoding="utf-8")
    return d


def _run(*args: str) -> None:
    sys.argv = ["journal", "context", *args]
    main()


def test_import_round_trips_the_prod_files(
    env: ConnectionFactory, owner: int, prod_dir: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    _run("import", "--user-id", str(owner), "--dir", str(prod_dir))
    files = SQLiteContextFileRepository(env).list_files(owner)
    assert [f.name for f in files] == ["glossary", "people", "places", "things", "topics"]
    assert {f"{f.name}.md": f.content for f in files} == PROD_FILES
    assert UserContextService(SQLiteContextFileRepository(env)).text_for(owner) == OLD_PROMPT_BLOCK
    assert "Imported 5 context files" in capsys.readouterr().out


def test_import_defaults_to_ocr_context_dir(
    env: ConnectionFactory, owner: int, prod_dir: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OCR_CONTEXT_DIR", str(prod_dir))
    _run("import", "--user-id", str(owner))
    assert len(SQLiteContextFileRepository(env).list_files(owner)) == 5


def test_import_twice_replaces_rather_than_duplicates(
    env: ConnectionFactory, owner: int, prod_dir: Path,
) -> None:
    _run("import", "--user-id", str(owner), "--dir", str(prod_dir))
    (prod_dir / "places.md").write_text("- Grasmere", encoding="utf-8")
    _run("import", "--user-id", str(owner), "--dir", str(prod_dir))
    files = {f.name: f.content for f in SQLiteContextFileRepository(env).list_files(owner)}
    assert len(files) == 5
    assert files["places"] == "- Grasmere"


def test_import_leaves_the_directory_alone(owner: int, prod_dir: Path) -> None:
    before = sorted(p.name for p in prod_dir.iterdir())
    _run("import", "--user-id", str(owner), "--dir", str(prod_dir))
    assert sorted(p.name for p in prod_dir.iterdir()) == before


def test_a_file_over_the_cap_stops_the_import_before_any_write(
    env: ConnectionFactory, owner: int, prod_dir: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    (prod_dir / "zz_big.md").write_text("a" * (MAX_FILE_BYTES + 1), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _run("import", "--user-id", str(owner), "--dir", str(prod_dir))
    assert exc.value.code == 1
    assert "zz_big.md" in capsys.readouterr().err
    assert SQLiteContextFileRepository(env).list_files(owner) == []


def test_unknown_user_and_missing_directory_exit_nonzero(
    owner: int, tmp_path: Path, prod_dir: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc:
        _run("import", "--user-id", "999", "--dir", str(prod_dir))
    assert exc.value.code == 1
    assert "No user 999" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        _run("import", "--user-id", str(owner), "--dir", str(tmp_path / "missing"))
    assert exc.value.code == 1
    assert "not a directory" in capsys.readouterr().err


def test_no_directory_given_or_configured_exits_nonzero(
    owner: int, capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc:
        _run("import", "--user-id", str(owner))
    assert exc.value.code == 1
    assert "--dir" in capsys.readouterr().err


def test_a_file_that_is_not_utf8_names_the_file(
    env: ConnectionFactory, owner: int, prod_dir: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    (prod_dir / "latin1.md").write_bytes("café".encode("latin-1"))
    with pytest.raises(SystemExit) as exc:
        _run("import", "--user-id", str(owner), "--dir", str(prod_dir))
    assert exc.value.code == 1
    assert "latin1.md" in capsys.readouterr().err
    assert SQLiteContextFileRepository(env).list_files(owner) == []
