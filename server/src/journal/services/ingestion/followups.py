"""The background jobs a newly ingested text entry gets.

The text and file ingest routes and the demo feed all call
:func:`queue_text_followups`, so a published diary entry is scored and
extracted exactly as one typed into the webapp. The storyline extension
check follows from entity extraction (see ``JobRunner``), not from here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from journal.config import Config
    from journal.services.jobs import JobRunner

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TextFollowups:
    mood_job_id: str | None
    entity_extraction_job_id: str | None


def queue_text_followups(
    job_runner: JobRunner,
    config: Config | None,
    *,
    entry_id: int,
    user_id: int,
    caller: str,
) -> TextFollowups:
    """Queue mood scoring (when enabled) and entity extraction for an entry.

    A job that fails to queue is logged under ``caller`` and skipped: the
    entry itself is already stored.
    """
    mood_job_id: str | None = None
    entity_extraction_job_id: str | None = None
    if config and config.enable_mood_scoring:
        try:
            mood_job_id = job_runner.submit_mood_score_entry(entry_id, user_id=user_id).id
        except Exception:
            log.warning("%s — failed to queue mood scoring", caller, exc_info=True)
    try:
        entity_extraction_job_id = job_runner.submit_entity_extraction(
            {"entry_id": entry_id}, user_id=user_id
        ).id
    except Exception:
        log.warning("%s — failed to queue entity extraction", caller, exc_info=True)
    return TextFollowups(mood_job_id, entity_extraction_job_id)
