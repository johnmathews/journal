"""The CLI's service wiring (``cli/_services.py``)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from journal.cli import _services as cli_services
from journal.cli._services import build_services
from journal.config import Config
from journal.db.factory import ConnectionFactory
from journal.db.user_repository import SQLiteUserRepository
from journal.vectorstore.store import InMemoryVectorStore

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_cli_extraction_names_each_account_by_its_own_author(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prod 2026-12-06: ``journal demo rebuild-entities`` gave the Pepys and
    Dorothy diaries an author called "John" (the global default), because the
    CLI built the extraction service without the user repository."""
    monkeypatch.setattr(cli_services, "ChromaVectorStore", lambda **_: InMemoryVectorStore())
    db_path = tmp_path / "cli.db"
    config = Config(
        db_path=db_path,
        anthropic_api_key="test",
        openai_api_key="test",
        journal_author_name="John",
    )

    _, _, extraction = build_services(config)
    user = SQLiteUserRepository(ConnectionFactory(db_path)).create_user(
        "pepys@demo.example", "Samuel Pepys"
    )

    assert extraction._get_author_name(user.id) == "Samuel Pepys"
