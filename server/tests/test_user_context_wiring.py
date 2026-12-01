"""The server and the CLI read each uploader's own context files (W8)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest

import journal.mcp_server.bootstrap as mcp_module
from journal.db.context_file_repository import SQLiteContextFileRepository
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository

if TYPE_CHECKING:
    from journal.config import Config


@pytest.fixture(autouse=True)
def _reset_services():
    mcp_module._services = None
    yield
    mcp_module._services = None


def _user_with_glossary(config: Config) -> int:
    factory = ConnectionFactory(config.db_path)
    run_migrations(factory.get())
    user = SQLiteUserRepository(factory).create_user("d@example.com", "Dorothy")
    SQLiteContextFileRepository(factory).put_file(user.id, "glossary", "Grasmere")
    factory.get().close()
    return user.id


def test_server_ingestion_reads_the_uploaders_files(config: Config, monkeypatch) -> None:
    user_id = _user_with_glossary(config)
    monkeypatch.setattr("journal.mcp_server.bootstrap.load_config", lambda: config)
    with patch("journal.mcp_server.bootstrap.ChromaVectorStore") as chroma:
        chroma.return_value = MagicMock()
        services = mcp_module._init_services()
    try:
        ingestion = services["ingestion"]
        assert "Grasmere" in ingestion._ocr_context(user_id)
        assert "Grasmere" in ingestion._transcription_context(user_id)
        assert services["context_file_repo"].list_files(user_id)[0].name == "glossary"

        # The runtime switch applies to the next voice note, not the next restart.
        services["runtime_settings"].set("transcription_context_enabled", False)
        assert ingestion._transcription_context(user_id) == ""
        assert "Grasmere" in ingestion._ocr_context(user_id)
    finally:
        runner = services.get("job_runner")
        if runner is not None:
            runner.shutdown(wait=True, cancel_futures=False)


def test_cli_ingestion_reads_the_uploaders_files(config: Config) -> None:
    from journal.cli._services import build_services

    user_id = _user_with_glossary(config)
    with patch("journal.cli._services.ChromaVectorStore"):
        ingestion, _, _ = build_services(config)
    assert "Grasmere" in ingestion._ocr_context(user_id)


def test_startup_warns_while_the_old_directory_is_not_imported(
    config: Config, monkeypatch, tmp_path, caplog,
) -> None:
    from dataclasses import replace

    old_dir = tmp_path / "context"
    old_dir.mkdir()
    (old_dir / "glossary.md").write_text("- Ritsya", encoding="utf-8")
    config = replace(config, ocr_context_dir=old_dir)
    monkeypatch.setattr("journal.mcp_server.bootstrap.load_config", lambda: config)

    def boot() -> list[str]:
        caplog.clear()
        mcp_module._services = None
        with caplog.at_level("WARNING"), patch(
            "journal.mcp_server.bootstrap.ChromaVectorStore",
        ) as chroma:
            chroma.return_value = MagicMock()
            services = mcp_module._init_services()
        services["job_runner"].shutdown(wait=True, cancel_futures=False)
        return [r.getMessage() for r in caplog.records if "context import" in r.getMessage()]

    warnings = boot()
    assert len(warnings) == 1
    assert "1 file" in warnings[0]

    _user_with_glossary(config)  # an account now has context files
    assert boot() == []
