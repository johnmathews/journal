"""Context files are per user: OCR and transcription read the uploader's own (W8).

These go through ``IngestionService`` with the real provider classes (fake SDK
clients), so they show what each model is actually sent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest

from journal.db.context_file_repository import SQLiteContextFileRepository
from journal.db.repository import SQLiteEntryRepository
from journal.db.user_repository import SQLiteUserRepository
from journal.providers.ocr import SYSTEM_PROMPT, AnthropicOCRProvider
from journal.providers.transcription import (
    GeminiTranscribeProvider,
    OpenAITranscribeProvider,
    _GeminiTranscriptionResponse,
)
from journal.services.chunking import FixedTokenChunker
from journal.services.ingestion import IngestionService
from journal.services.user_context import UserContextService, compose_context_text
from journal.vectorstore.store import InMemoryVectorStore
from tests.test_providers.test_gemini_transcribe import _mock_response as _gemini_response

if TYPE_CHECKING:
    from journal.db.factory import ConnectionFactory


# ── compose_context_text: the same blob the old directory loader made ──


def test_compose_sorts_by_name_and_heads_each_file() -> None:
    text = compose_context_text([("places", "Grasmere\n"), ("my_people-list", " Ada ")])
    assert text == "# my people list\n\nAda\n\n# places\n\nGrasmere"


def test_compose_skips_empty_files_and_nothing_is_empty() -> None:
    assert compose_context_text([("blank", "  \n")]) == ""
    assert compose_context_text([]) == ""


# ── fixtures ──


@pytest.fixture
def people(factory: ConnectionFactory) -> tuple[int, int, int]:
    users = SQLiteUserRepository(factory)
    files = SQLiteContextFileRepository(factory)
    owner = users.create_user("owner@example.com", "John").id
    dorothy = users.create_user("dorothy@example.com", "Dorothy Wordsworth").id
    blank = users.create_user("new@example.com", "New").id
    files.put_file(owner, "glossary", "Ritsya")
    files.put_file(dorothy, "glossary", "Grasmere")
    return owner, dorothy, blank


@pytest.fixture
def anthropic_client() -> MagicMock:
    client = MagicMock(name="anthropic.Anthropic")
    message = MagicMock()
    message.content = [MagicMock(text="A day at Grasmere with William.")]
    client.messages.create.return_value = message
    return client


def _ingestion(
    factory: ConnectionFactory,
    *,
    ocr: Any = None,  # noqa: ANN401
    transcription: Any = None,  # noqa: ANN401
    transcription_context_enabled: bool = True,
) -> IngestionService:
    embeddings = MagicMock()
    embeddings.embed_texts.side_effect = lambda texts: [[0.1, 0.2, 0.3] for _ in texts]
    return IngestionService(
        repository=SQLiteEntryRepository(factory),
        vector_store=InMemoryVectorStore(),
        ocr_provider=ocr or MagicMock(),
        transcription_provider=transcription or MagicMock(),
        embeddings_provider=embeddings,
        chunker=FixedTokenChunker(max_tokens=150, overlap_tokens=40),
        preprocess_images=False,
        user_context=UserContextService(
            SQLiteContextFileRepository(factory),
            transcription_enabled=lambda: transcription_context_enabled,
        ),
    )


def _anthropic_ocr(client: MagicMock) -> AnthropicOCRProvider:
    with patch("journal.providers.ocr.anthropic.Anthropic", return_value=client):
        return AnthropicOCRProvider(api_key="k", model="claude-opus-4-6", max_tokens=1024)


def _system_text(client: MagicMock) -> str:
    return client.messages.create.call_args.kwargs["system"][0]["text"]


# ── OCR ──


def test_ocr_for_user_2_reads_user_2s_glossary_and_not_the_owners(
    factory: ConnectionFactory, people: tuple[int, int, int], anthropic_client: MagicMock,
) -> None:
    _, dorothy, _ = people
    service = _ingestion(factory, ocr=_anthropic_ocr(anthropic_client))
    service.ingest_image(b"page", "image/jpeg", "2026-05-14", user_id=dorothy)
    system = _system_text(anthropic_client)
    assert "Grasmere" in system
    assert "Ritsya" not in system


def test_ocr_for_the_owner_reads_the_owners_glossary(
    factory: ConnectionFactory, people: tuple[int, int, int], anthropic_client: MagicMock,
) -> None:
    owner, _, _ = people
    service = _ingestion(factory, ocr=_anthropic_ocr(anthropic_client))
    service.ingest_image(b"page", "image/jpeg", "2026-11-30", user_id=owner)
    system = _system_text(anthropic_client)
    assert "Ritsya" in system
    assert "Grasmere" not in system


def test_ocr_for_a_user_with_no_files_gets_no_glossary(
    factory: ConnectionFactory, people: tuple[int, int, int], anthropic_client: MagicMock,
) -> None:
    _, _, blank = people
    service = _ingestion(factory, ocr=_anthropic_ocr(anthropic_client))
    service.ingest_image(b"page", "image/jpeg", "2026-11-30", user_id=blank)
    assert _system_text(anthropic_client) == SYSTEM_PROMPT


def test_an_edit_reaches_the_next_upload_without_a_reload(
    factory: ConnectionFactory, people: tuple[int, int, int], anthropic_client: MagicMock,
) -> None:
    _, dorothy, _ = people
    service = _ingestion(factory, ocr=_anthropic_ocr(anthropic_client))
    SQLiteContextFileRepository(factory).put_file(dorothy, "glossary", "Alfoxden")
    service.ingest_image(b"page", "image/jpeg", "2026-01-20", user_id=dorothy)
    assert "Alfoxden" in _system_text(anthropic_client)


# ── transcription ──


def _whisper() -> tuple[OpenAITranscribeProvider, dict[str, Any]]:
    sent: dict[str, Any] = {}

    class _Transcriptions:
        def create(self, **kwargs: Any) -> object:  # noqa: ANN401
            sent.update(kwargs)
            return type("R", (), {"text": "We walked to Grasmere.", "logprobs": None})()

    class _Client:
        audio = type("A", (), {"transcriptions": _Transcriptions()})()

    with patch("journal.providers.transcription.openai.OpenAI", return_value=_Client()):
        provider = OpenAITranscribeProvider(api_key="k", model="gpt-4o-transcribe")
    return provider, sent


def test_whisper_prompt_is_the_uploaders_own(
    factory: ConnectionFactory, people: tuple[int, int, int],
) -> None:
    _, dorothy, _ = people
    provider, sent = _whisper()
    service = _ingestion(factory, transcription=provider)
    service.ingest_voice(b"audio", "audio/mpeg", "2026-05-14", user_id=dorothy)
    assert "Grasmere" in sent["prompt"]
    assert "Ritsya" not in sent["prompt"]


def test_whisper_gets_no_prompt_for_a_user_with_no_files(
    factory: ConnectionFactory, people: tuple[int, int, int],
) -> None:
    _, _, blank = people
    provider, sent = _whisper()
    service = _ingestion(factory, transcription=provider)
    service.ingest_voice(b"audio", "audio/mpeg", "2026-11-30", user_id=blank)
    assert "prompt" not in sent


def test_the_runtime_switch_turns_transcription_context_off(
    factory: ConnectionFactory, people: tuple[int, int, int],
) -> None:
    _, dorothy, _ = people
    provider, sent = _whisper()
    service = _ingestion(
        factory, transcription=provider, transcription_context_enabled=False,
    )
    service.ingest_voice(b"audio", "audio/mpeg", "2026-05-14", user_id=dorothy)
    assert "prompt" not in sent


def test_gemini_transcription_instruction_is_the_uploaders_own(
    factory: ConnectionFactory, people: tuple[int, int, int],
) -> None:
    _, dorothy, _ = people
    client = MagicMock(name="genai.Client")
    client.models.generate_content.return_value = _gemini_response(
        _GeminiTranscriptionResponse(text="We walked to Grasmere.", uncertain_phrases=[]),
    )
    with patch("journal.providers.transcription.genai.Client", return_value=client):
        provider = GeminiTranscribeProvider(api_key="k")
    service = _ingestion(factory, transcription=provider)
    service.ingest_voice(b"audio", "audio/mpeg", "2026-05-14", user_id=dorothy)
    instruction = client.models.generate_content.call_args.kwargs["config"].system_instruction
    assert "Grasmere" in instruction
    assert "Ritsya" not in instruction
