"""The Gemini adapters stay on the `v1beta` API.

google-genai 3 changed its default from `v1beta` to `v1`. The OCR and
transcription adapters were built and verified on `v1beta`, so they ask for
it explicitly.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from journal.providers.ocr import GeminiOCRProvider
from journal.providers.transcription import GeminiTranscribeProvider


@pytest.mark.parametrize(
    ("module", "provider_cls"),
    [
        ("journal.providers.ocr", GeminiOCRProvider),
        ("journal.providers.transcription", GeminiTranscribeProvider),
    ],
)
def test_gemini_client_pins_v1beta(module: str, provider_cls: type) -> None:
    with patch(f"{module}.genai.Client") as client_cls:
        provider_cls(api_key="test-key")

    kwargs = client_cls.call_args.kwargs
    assert kwargs["api_key"] == "test-key"
    assert kwargs["http_options"].api_version == "v1beta"
