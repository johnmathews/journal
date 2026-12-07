"""Every Anthropic call says who it is for (``journal.llm_user``).

The home server's LLM gateway attributes usage per person from the Messages
API's own ``metadata.user_id``. Journal sends an opaque id: the user's database
id as a string, ``demo`` for a demo account, and nothing when no user is behind
the call. These tests prove each boundary that knows the user sets it — the
auth middleware for REST and MCP requests, ``run_job`` for background jobs —
and that the providers send it on the wire.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest

from journal.auth import build_auth_middleware_stack
from journal.db.jobs_repository import SQLiteJobRepository
from journal.db.repository import SQLiteEntryRepository
from journal.db.user_repository import SQLiteUserRepository
from journal.llm_user import llm_metadata, llm_user_id, llm_user_scope
from journal.providers.reranker import AnthropicReranker, RerankCandidate
from journal.services.auth import AuthService
from journal.services.chunking import FixedTokenChunker
from journal.services.ingestion import IngestionService
from journal.services.jobs.run_job import run_job
from journal.services.query import QueryService
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from collections.abc import Generator

    from starlette.testclient import TestClient

    from journal.db.factory import ConnectionFactory

_PASSWORD = "correct horse battery"
_SRC = Path(__file__).resolve().parents[1] / "src" / "journal"


# ---------------------------------------------------------------- the value


def test_a_user_is_their_id_a_demo_account_is_demo_and_no_user_is_nothing() -> None:
    assert llm_user_id(42) == "42"
    assert llm_user_id(42, is_demo=True) == "demo"
    assert llm_user_id(None) is None


def test_metadata_is_sent_only_inside_a_scope_and_the_scope_resets() -> None:
    assert llm_metadata() == {}
    with llm_user_scope(7):
        assert llm_metadata() == {"metadata": {"user_id": "7"}}
        with llm_user_scope(None):
            assert llm_metadata() == {}
        assert llm_metadata() == {"metadata": {"user_id": "7"}}
    assert llm_metadata() == {}


# ------------------------------------------------------------- the provider


def _reranker() -> tuple[AnthropicReranker, MagicMock]:
    fake_client = MagicMock(name="anthropic.Anthropic")
    response = MagicMock()
    block = MagicMock()
    block.text = json.dumps({"ranking": [{"index": 1, "score": 0.9}]})
    response.content = [block]
    fake_client.messages.create.return_value = response
    with patch("journal.providers.reranker.anthropic.Anthropic", return_value=fake_client):
        reranker = AnthropicReranker(api_key="test-key")
    return reranker, fake_client


def test_a_provider_call_inside_a_users_scope_carries_their_id() -> None:
    reranker, client = _reranker()
    with llm_user_scope(42):
        reranker.rerank("q", [RerankCandidate(id="1", text="a")], top_k=1)
    assert client.messages.create.call_args.kwargs["metadata"] == {"user_id": "42"}


def test_a_provider_call_with_no_user_carries_no_metadata() -> None:
    reranker, client = _reranker()
    reranker.rerank("q", [RerankCandidate(id="1", text="a")], top_k=1)
    assert "metadata" not in client.messages.create.call_args.kwargs


# ----------------------------------------------------------- a REST request


@pytest.fixture
def search_app(
    factory: ConnectionFactory,
) -> Generator[tuple[TestClient, dict[str, Any], MagicMock]]:
    """The real search route behind the real auth middleware, with the
    reranker's Anthropic client faked; one owner and one demo account."""
    from mcp.server.mcpserver import MCPServer

    from journal.api import register_api_routes

    user_repo = SQLiteUserRepository(factory)
    auth = AuthService(user_repo=user_repo, secret_key="test-secret")
    owner = auth.register_user("owner@example.com", _PASSWORD, "Owner")
    user_repo.update_user(owner.id, email_verified=True)
    demo = auth.register_user("pepys@demo.example", _PASSWORD, "Samuel Pepys")
    user_repo.update_user(demo.id, email_verified=True, is_demo=True)

    embeddings = MagicMock(name="embeddings")
    embeddings.embed_texts.side_effect = lambda texts: [[0.1] * 8 for _ in texts]
    embeddings.embed_query.return_value = [0.1] * 8
    vector_store = MagicMock(name="vector_store")
    vector_store.search.return_value = []
    repo = SQLiteEntryRepository(factory)
    ingestion = IngestionService(
        repository=repo,
        vector_store=vector_store,
        ocr_provider=MagicMock(),
        transcription_provider=MagicMock(),
        embeddings_provider=embeddings,
        chunker=FixedTokenChunker(max_tokens=150, overlap_tokens=40),
        preprocess_images=False,
    )
    for user_id in (owner.id, demo.id):
        ingestion.ingest_text(
            "The plague is in the city.", "2026-01-04", "text_entry",
            skip_mood=True, user_id=user_id,
        )
    reranker, client = _reranker()
    query = QueryService(
        repository=repo, vector_store=vector_store,
        embeddings_provider=embeddings, reranker=reranker,
    )
    services: dict[str, Any] = {"auth_service": auth, "user_repo": user_repo, "query": query}
    test_mcp = MCPServer("test-llm-user")
    register_api_routes(test_mcp, lambda: services)
    app = build_auth_middleware_stack(test_mcp.streamable_http_app(), auth)
    sessions = {
        "owner": (owner.id, auth.create_session(owner.id)),
        "demo": (demo.id, auth.create_session(demo.id)),
    }
    with ContractTestClient(app) as tc:
        yield tc, sessions, client


def _search(client: TestClient, session: str) -> None:
    response = client.get("/api/search", params={"q": "plague"}, cookies={"session_id": session})
    assert response.status_code == 200, response.text


def test_a_users_search_sends_their_id(
    search_app: tuple[TestClient, dict[str, Any], MagicMock],
) -> None:
    client, sessions, anthropic_client = search_app
    owner_id, session = sessions["owner"]
    _search(client, session)
    assert anthropic_client.messages.create.called
    assert anthropic_client.messages.create.call_args.kwargs["metadata"] == {
        "user_id": str(owner_id)
    }


def test_a_demo_accounts_search_sends_demo(
    search_app: tuple[TestClient, dict[str, Any], MagicMock],
) -> None:
    client, sessions, anthropic_client = search_app
    _, session = sessions["demo"]
    _search(client, session)
    assert anthropic_client.messages.create.called
    assert anthropic_client.messages.create.call_args.kwargs["metadata"] == {
        "user_id": "demo"
    }


# ----------------------------------------------------------- a background job


def _metadata_in_job(factory: ConnectionFactory, user_id: int | None) -> dict[str, Any]:
    jobs = SQLiteJobRepository(factory)
    job = jobs.create("mood_score_entry", {"entry_id": 1}, user_id=user_id)
    seen: dict[str, Any] = {}

    def worker(ctx: Any, job_id: str, params: dict[str, Any]) -> None:
        seen.update(llm_metadata())

    run_job(worker, SimpleNamespace(jobs=jobs), job.id, {})  # type: ignore[arg-type]
    return seen


def test_a_users_job_sends_their_id(factory: ConnectionFactory) -> None:
    user = SQLiteUserRepository(factory).create_user("a@example.com", "A")
    assert _metadata_in_job(factory, user.id) == {"metadata": {"user_id": str(user.id)}}


def test_a_demo_accounts_job_sends_demo(factory: ConnectionFactory) -> None:
    users = SQLiteUserRepository(factory)
    user = users.create_user("pepys@demo.example", "Samuel Pepys")
    users.update_user(user.id, is_demo=True)
    assert _metadata_in_job(factory, user.id) == {"metadata": {"user_id": "demo"}}


def test_a_job_with_no_user_sends_no_metadata(factory: ConnectionFactory) -> None:
    assert _metadata_in_job(factory, None) == {}


# ------------------------------------------------------------- the CLI


def _metadata_in_cli(db_path: Path, argv: list[str]) -> dict[str, Any]:
    """What an Anthropic call made inside a ``journal`` command would send."""
    import journal.cli as cli
    from journal.config import Config

    seen: dict[str, Any] = {}

    def fake_demo(_args: Any, _config: Any) -> None:
        seen.update(llm_metadata())

    with (
        patch.object(cli, "cmd_demo", fake_demo),
        patch.object(cli, "load_config", return_value=Config(db_path=db_path)),
        patch.object(cli, "setup_logging"),
        patch("sys.argv", ["journal", *argv]),
    ):
        cli.main()
    return seen


def test_a_cli_command_for_a_demo_account_sends_demo(
    factory: ConnectionFactory, tmp_db_path: Path
) -> None:
    # 2026-12-07: `journal demo rebuild-entities` ran outside any scope and the gateway counted
    # ~$33 of demo extraction as user `none`.
    users = SQLiteUserRepository(factory)
    user = users.create_user("pepys@demo.example", "Samuel Pepys")
    users.update_user(user.id, is_demo=True)
    argv = ["demo", "rebuild-entities", "--user-id", str(user.id)]
    assert _metadata_in_cli(tmp_db_path, argv) == {"metadata": {"user_id": "demo"}}


def test_a_cli_command_for_a_person_sends_their_id(
    factory: ConnectionFactory, tmp_db_path: Path
) -> None:
    user = SQLiteUserRepository(factory).create_user("a@example.com", "A")
    argv = ["demo", "rebuild-entities", "--user-id", str(user.id)]
    assert _metadata_in_cli(tmp_db_path, argv) == {"metadata": {"user_id": str(user.id)}}


def test_a_cli_command_with_no_user_sends_no_metadata(
    factory: ConnectionFactory, tmp_db_path: Path
) -> None:
    import journal.cli as cli
    from journal.config import Config

    with cli.llm_user_for(SimpleNamespace(), Config(db_path=tmp_db_path)):
        assert llm_metadata() == {}


def test_an_unreadable_account_still_sends_the_raw_id(tmp_path: Path) -> None:
    # Never `none`: the gateway counts an id it does not know as `other`.
    import journal.cli as cli
    from journal.config import Config

    missing = Config(db_path=tmp_path / "missing" / "x.db")
    with cli.llm_user_for(SimpleNamespace(user_id=9), missing):
        assert llm_metadata() == {"metadata": {"user_id": "9"}}


# ------------------------------------------------------------------ the guard


def _create_calls(tree: ast.AST) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "create"
        and isinstance(node.func.value, ast.Attribute)
        and node.func.value.attr == "messages"
    ]


def _passes_llm_metadata(call: ast.Call) -> bool:
    return any(
        kw.arg is None
        and isinstance(kw.value, ast.Call)
        and isinstance(kw.value.func, ast.Name)
        and kw.value.func.id == "llm_metadata"
        for kw in call.keywords
    )


def test_every_anthropic_call_passes_llm_metadata() -> None:
    """A new ``messages.create`` without ``**llm_metadata()`` would be
    counted as nobody's by the gateway."""
    calls: list[str] = []
    missing: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        for call in _create_calls(ast.parse(path.read_text(), filename=str(path))):
            where = f"{path.relative_to(_SRC)}:{call.lineno}"
            calls.append(where)
            if not _passes_llm_metadata(call):
                missing.append(where)
    assert len(calls) >= 14  # the scan sees the providers, not nothing
    assert missing == []
