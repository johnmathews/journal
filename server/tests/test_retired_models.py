"""No model the provider has retired may appear in the server's source.

A retired model answers every call with a 404, and the callers log a warning
and carry on, so a stale default fails silently: `claude-sonnet-4-5` was
retired on 2026-11-30 and mood scoring stopped scoring anything. Add a model
here when its provider announces its retirement.
"""

from pathlib import Path

import pytest

RETIRED_MODELS: dict[str, str] = {
    "claude-sonnet-4-5": "2026-11-30",
}

SOURCE_ROOT = Path(__file__).resolve().parents[1] / "src" / "journal"


@pytest.mark.parametrize("model", sorted(RETIRED_MODELS))
def test_no_retired_model_in_source(model: str) -> None:
    hits = [
        f"{path.relative_to(SOURCE_ROOT)}:{number}"
        for path in sorted(SOURCE_ROOT.rglob("*.py"))
        for number, line in enumerate(path.read_text().splitlines(), start=1)
        if f'"{model}"' in line or f"'{model}'" in line
    ]
    assert hits == [], f"{model} was retired on {RETIRED_MODELS[model]}; still used at {hits}"
