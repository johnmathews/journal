"""A demo account cannot make the server pay a model provider (W21).

The demo accounts are open to anyone with the shared password. A visitor may
read everything, but nothing a visitor does may call Anthropic, OpenAI or
Gemini, with one exception the owner chose: ``GET /api/search`` keeps full
hybrid search (one query embedding, plus a rerank in production).

The test serves every real REST route behind the real auth middleware, with
real repositories and a spy on every paid provider and paid service method.
It calls each route as a demo account and fails on any route that reaches a
spy. A new route that calls a provider fails here unless the demo policy
denies it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from journal.auth import build_auth_middleware_stack
from journal.db.context_file_repository import SQLiteContextFileRepository
from journal.db.factory import ConnectionFactory
from journal.db.fitness_repository import FitnessRepository
from journal.db.jobs_repository import SQLiteJobRepository
from journal.db.migrations import run_migrations
from journal.db.repository import SQLiteEntryRepository
from journal.db.storyline_repository import SQLiteStorylineRepository
from journal.db.user_repository import SQLiteUserRepository
from journal.entitystore.store import SQLiteEntityStore
from journal.services.auth import AuthService
from journal.services.chunking import FixedTokenChunker
from journal.services.ingestion import IngestionService
from journal.services.query import QueryService
from tests.contract_check import ContractTestClient

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from starlette.testclient import TestClient

_PASSWORD = "correct horse battery"

#: The one demo-reachable route allowed to call a provider (owner, 2026-12-02).
_PAID_BUT_ALLOWED: frozenset[tuple[str, str]] = frozenset({("GET", "/api/search")})

#: Conversation methods that only read or delete stored rows.
_FREE_CONVERSATION_METHODS = frozenset({"list", "get", "delete"})

_BODY: dict[str, Any] = {
    "q": "plague",
    "question": "What happened?",
    "answer": "Nothing.",
    "message": "And then?",
    "text": "A new entry about the plague.",
    "final_text": "Edited text.",
    "mode": "force",
    "name": "Renamed",
    "entity_ids": [1],
    "survivor_id": 1,
    "absorbed_ids": [2],
}
_QUERY = {"q": "plague", "start_date": "2026-01-01", "end_date": "2026-12-31"}


class _Spies:
    """Every paid provider and every paid service method the routes can reach."""

    def __init__(self) -> None:
        self.embeddings = MagicMock(name="embeddings")
        self.embeddings.embed_texts.side_effect = lambda texts: [[0.1] * 8 for _ in texts]
        self.embeddings.embed_query.return_value = [0.1] * 8
        self.ocr = MagicMock(name="ocr")
        self.transcription = MagicMock(name="transcription")
        self.answer = MagicMock(name="answer")
        self.conversation = MagicMock(name="conversation")
        self.conversation.list.return_value = []
        self.conversation.get.return_value = None
        self.conversation.delete.return_value = False
        self.job_runner = MagicMock(name="job_runner")

    def reset(self) -> None:
        for spy in (
            self.embeddings,
            self.ocr,
            self.transcription,
            self.answer,
            self.conversation,
            self.job_runner,
        ):
            spy.reset_mock()

    def paid_calls(self) -> list[str]:
        calls: list[str] = []
        calls += [f"embeddings.{c[0]}" for c in self.embeddings.method_calls]
        calls += [f"ocr.{c[0]}" for c in self.ocr.method_calls]
        calls += [f"transcription.{c[0]}" for c in self.transcription.method_calls]
        calls += [f"answer.{c[0]}" for c in self.answer.method_calls]
        calls += [
            f"conversation.{c[0]}"
            for c in self.conversation.method_calls
            if c[0].split(".")[0] not in _FREE_CONVERSATION_METHODS
        ]
        calls += [
            f"job_runner.{c[0]}"
            for c in self.job_runner.method_calls
            if c[0].startswith(("submit", "queue"))
        ]
        return calls


def _concrete_path(template: str) -> str:
    def fill(match: re.Match[str]) -> str:
        name, _, kind = match.group(1).partition(":")
        if kind == "int":
            return "1"
        if name == "source":
            return "garmin"
        return "sample"

    return re.sub(r"\{([^}]+)\}", fill, template)


@pytest.fixture
def factory(tmp_path: Path) -> ConnectionFactory:
    f = ConnectionFactory(tmp_path / "demo_free.db")
    run_migrations(f.get())
    return f


@pytest.fixture
def spies() -> _Spies:
    return _Spies()


@pytest.fixture
def world(factory: ConnectionFactory, spies: _Spies) -> dict[str, Any]:
    """Real repositories with one demo account that owns a little of everything."""
    from journal.config import Config
    from journal.services.runtime_settings import RuntimeSettings

    user_repo = SQLiteUserRepository(factory)
    auth = AuthService(user_repo=user_repo, secret_key="test-secret")
    demo = auth.register_user("pepys@demo.example", _PASSWORD, "Samuel Pepys")
    user_repo.update_user(demo.id, email_verified=True, is_demo=True)
    owner = auth.register_user("owner@example.com", _PASSWORD, "Owner")
    user_repo.update_user(owner.id, email_verified=True)

    repo = SQLiteEntryRepository(factory)
    vector_store = MagicMock(name="vector_store")
    vector_store.search.return_value = []
    ingestion = IngestionService(
        repository=repo,
        vector_store=vector_store,
        ocr_provider=spies.ocr,
        transcription_provider=spies.transcription,
        embeddings_provider=spies.embeddings,
        chunker=FixedTokenChunker(max_tokens=150, overlap_tokens=40),
        preprocess_images=False,
    )
    query = QueryService(
        repository=repo, vector_store=vector_store, embeddings_provider=spies.embeddings
    )
    entity_store = SQLiteEntityStore(factory)
    storylines = SQLiteStorylineRepository(factory)

    # Seed: an entry, two entities and a storyline owned by the demo account.
    ingestion.ingest_text(
        "The plague is in the city.", "2026-01-04", "text_entry", skip_mood=True, user_id=demo.id
    )
    first = entity_store.create_entity("person", "Elizabeth", "", "2026-01-04", user_id=demo.id)
    entity_store.create_entity("person", "Will Hewer", "", "2026-01-04", user_id=demo.id)
    storylines.create_storyline(demo.id, [first.id], "Elizabeth")

    config = Config()
    services: dict[str, Any] = {
        "auth_service": auth,
        "user_repo": user_repo,
        "ingestion": ingestion,
        "query": query,
        "entity_store": entity_store,
        "storyline_repository": storylines,
        "job_repository": SQLiteJobRepository(factory),
        "fitness_repo": FitnessRepository(factory),
        "context_file_repo": SQLiteContextFileRepository(factory),
        "config": config,
        "runtime_settings": RuntimeSettings(factory, config),
        "db_factory": factory,
        "answer": spies.answer,
        "conversation": spies.conversation,
        "job_runner": spies.job_runner,
        "email_service": MagicMock(name="email_service"),
        "notification_service": MagicMock(name="notification_service"),
    }
    return {
        "services": services,
        "auth": auth,
        "demo_session": auth.create_session(demo.id),
        "owner_session": auth.create_session(owner.id),
    }


@pytest.fixture
def app_and_routes(world: dict[str, Any]) -> Generator[tuple[TestClient, list[tuple[str, str]]]]:
    from mcp.server.mcpserver import MCPServer

    from journal.api import register_api_routes
    from journal.auth_api import register_admin_routes, register_auth_routes

    services = world["services"]
    test_mcp = MCPServer("test-demo-free")
    register_api_routes(test_mcp, lambda: services)
    register_auth_routes(test_mcp, lambda: services)
    register_admin_routes(test_mcp, lambda: services)
    routes = [
        (method, _concrete_path(route.path))
        for route in test_mcp._custom_starlette_routes
        for method in sorted(set(route.methods or ()) - {"HEAD"})
    ]
    # Reads first, so a write that slips through cannot delete the seeded rows
    # before the reads that need them run.
    routes.sort(key=lambda r: r[0] != "GET")
    app = build_auth_middleware_stack(test_mcp.streamable_http_app(), world["auth"])
    # Error responses from half-wired services are expected; only provider
    # calls matter. 2xx bodies are still checked against the contract.
    with ContractTestClient(app, raise_server_exceptions=False) as tc:
        yield tc, routes


def _call(client: TestClient, method: str, path: str, session: str) -> int:
    cookies = {"session_id": session}
    if method == "GET":
        resp = client.get(path, params=_QUERY, cookies=cookies)
    else:
        resp = client.request(method, path, json=_BODY, cookies=cookies)
    return resp.status_code


def test_no_demo_reachable_route_calls_a_provider(
    app_and_routes: tuple[TestClient, list[tuple[str, str]]],
    world: dict[str, Any],
    spies: _Spies,
) -> None:
    client, routes = app_and_routes
    assert len(routes) > 100  # the whole REST surface, not a stub
    offenders: list[str] = []
    for method, path in routes:
        if path == "/api/auth/logout":
            continue  # would end the session the loop is using; it calls no provider
        spies.reset()
        status = _call(client, method, path, world["demo_session"])
        paid = spies.paid_calls()
        if paid and (method, path) not in _PAID_BUT_ALLOWED:
            offenders.append(f"{method} {path} -> {status}: {paid}")
    assert offenders == [], "Demo-reachable routes that call a paid provider:\n" + "\n".join(
        offenders
    )


def test_demo_search_still_uses_hybrid_search(
    app_and_routes: tuple[TestClient, list[tuple[str, str]]],
    world: dict[str, Any],
    spies: _Spies,
) -> None:
    """The owner's one exception, and proof the spies see real provider calls."""
    client, _ = app_and_routes
    spies.reset()
    assert _call(client, "GET", "/api/search", world["demo_session"]) == 200
    assert spies.embeddings.embed_query.called


@pytest.mark.parametrize(
    ("method", "path", "spy"),
    [
        ("POST", "/api/search/answer", "answer"),
        ("POST", "/api/conversations/1/messages", "conversation"),
        ("POST", "/api/entities/extract", "job_runner"),
        ("POST", "/api/entries/ingest/text", "embeddings"),
    ],
)
def test_the_spies_catch_paid_routes_for_a_normal_account(
    app_and_routes: tuple[TestClient, list[tuple[str, str]]],
    world: dict[str, Any],
    spies: _Spies,
    method: str,
    path: str,
    spy: str,
) -> None:
    """Guards the harness: the same calls from a normal account do reach a spy."""
    client, _ = app_and_routes
    spies.reset()
    _call(client, method, path, world["owner_session"])
    assert any(call.startswith(f"{spy}.") for call in spies.paid_calls()), spies.paid_calls()
