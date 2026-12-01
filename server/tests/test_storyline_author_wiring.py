"""The server and the CLI build the storyline engine with the account's author (W11)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest

import journal.mcp_server.bootstrap as mcp_module
from journal.cli._services import build_storyline_stack
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.providers.storyline_narrator import NarratorAuthor
from journal.services.storylines.author import AUTHOR_PRONOUNS_KEY

if TYPE_CHECKING:
    from journal.config import Config
    from journal.services.storylines.engine import StorylineEngine


@pytest.fixture(autouse=True)
def _reset_services():
    mcp_module._services = None
    yield
    mcp_module._services = None


def _add_dorothy(config: Config) -> int:
    factory = ConnectionFactory(config.db_path)
    run_migrations(factory.get())
    users = SQLiteUserRepository(factory)
    user = users.create_user("dorothy@example.com", "Dorothy Wordsworth")
    users.set_preference(user.id, AUTHOR_PRONOUNS_KEY, "she")
    factory.get().close()
    return user.id


def _author_of(engine: StorylineEngine, user_id: int) -> NarratorAuthor | None:
    # The engine asks this when it narrates any storyline owned by user_id.
    assert engine._author_for is not None
    return engine._author_for(user_id)


def test_server_engine_narrates_as_the_account(config: Config, monkeypatch) -> None:
    user_id = _add_dorothy(config)
    monkeypatch.setattr("journal.mcp_server.bootstrap.load_config", lambda: config)
    with patch("journal.mcp_server.bootstrap.ChromaVectorStore") as chroma:
        chroma.return_value = MagicMock()
        services = mcp_module._init_services()
    try:
        engine = services["storyline_engine"]
        assert engine is not None
        assert _author_of(engine, user_id) == NarratorAuthor(
            name="Dorothy Wordsworth", pronouns="she",
        )
    finally:
        runner = services.get("job_runner")
        if runner is not None:
            runner.shutdown(wait=True, cancel_futures=False)


def test_cli_engine_narrates_as_the_account(config: Config) -> None:
    user_id = _add_dorothy(config)
    stack = build_storyline_stack(config)
    assert _author_of(stack.engine, user_id) == NarratorAuthor(
        name="Dorothy Wordsworth", pronouns="she",
    )
