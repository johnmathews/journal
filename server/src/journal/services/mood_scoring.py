"""Mood scoring service — bridges the `MoodScorer` provider and
the SQLite repository.

Kept as a thin layer with one job: run the scorer against an
entry, translate the provider's `RawMoodScore` objects into the
repository's `(dimension, score, confidence)` tuples, persist them
via `replace_mood_scores`.

Two entry points, for two kinds of caller:

- `score_entry` logs and never raises. Inline ingestion uses it:
  ingestion must never fail because mood scoring had a bad day.
- `score_entry_or_raise` raises when the model call fails or returns
  nothing usable. The `mood_score_entry` job and the backfill use it,
  so a failed call ends as a failed job or a counted error instead of
  a success with nothing written (#88).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from journal.db.repository import EntryRepository
    from journal.providers.mood_scorer import MoodScorer
    from journal.services.mood_dimensions import MoodDimension

log = logging.getLogger(__name__)


class MoodScoringError(Exception):
    """The scorer answered but gave nothing usable to store."""


class MoodScoringService:
    """Compose a `MoodScorer` provider with an `EntryRepository`
    and a cached view of the current `MoodDimension` set.

    Callers (ingestion, backfill CLI) pass the entry id + text and
    let the service handle scoring, persistence, and failure
    logging. The dimension tuple is held as an attribute rather
    than passed per call because every caller uses the same
    currently-loaded set and there's no test value in allowing
    per-call overrides.
    """

    def __init__(
        self,
        scorer: MoodScorer,
        repository: EntryRepository,
        dimensions: tuple[MoodDimension, ...],
    ) -> None:
        self._scorer = scorer
        self._repo = repository
        self._dimensions = dimensions

    @property
    def dimensions(self) -> tuple[MoodDimension, ...]:
        return self._dimensions

    def score_entry(self, entry_id: int, text: str) -> int:
        """Score a single entry and persist the results.

        Returns the number of scores written. Zero means there was
        nothing to score, the scorer returned nothing usable, or the
        model call raised. A warning is logged for the last two, and
        the caller (inline ingestion) carries on unchanged.

        Never raises. Callers that must know about a failure use
        `score_entry_or_raise`.
        """
        try:
            return self.score_entry_or_raise(entry_id, text)
        except Exception as e:  # noqa: BLE001 — enrichment must not break ingestion
            log.warning("Mood scorer failed for entry %d: %s", entry_id, e)
            return 0

    def score_entry_or_raise(self, entry_id: int, text: str) -> int:
        """Score a single entry and persist the results, or raise.

        Returns the number of scores written, or 0 when there is
        nothing to score (no dimensions loaded, or empty text): those
        are not failures.

        Raises the scorer's own exception when the model call fails,
        so `friendly_error` and `is_transient` see the real type, and
        `MoodScoringError` when the call returns no scores. Nothing is
        written in either case.
        """
        if not self._dimensions:
            log.debug(
                "Mood scoring skipped for entry %d: no dimensions loaded",
                entry_id,
            )
            return 0
        if not text or not text.strip():
            log.debug(
                "Mood scoring skipped for entry %d: empty text", entry_id
            )
            return 0

        raw_scores = self._scorer.score(text, self._dimensions)
        if not raw_scores:
            raise MoodScoringError(
                f"Mood scorer returned no scores for entry {entry_id}"
            )

        rows: list[tuple[str, float, float | None, str | None]] = [
            (r.dimension_name, r.value, r.confidence, r.rationale)
            for r in raw_scores
        ]
        self._repo.replace_mood_scores(entry_id, rows)
        log.info(
            "Recorded %d mood scores for entry %d", len(rows), entry_id
        )
        return len(rows)
