"""Which diary entries a demo account is due, and publishing one (W16).

A demo account names its diary in the ``demo_corpus`` preference (``pepys``
or ``dorothy``). From :data:`FEED_START` up to today, one entry is due about
every ``DEMO_FEED_EVERY_DAYS`` days, counted from the latest day the account's
``demo_feed_ledger`` records (see :func:`due_entries`). Publishing goes through
the same ingest call and follow-up jobs as an entry typed into the webapp,
several paid model calls each, so the gap sets what the demo costs.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from journal.demo.mapping import dorothy_entry_for, pepys_entry_for
from journal.services.ingestion.followups import queue_text_followups

if TYPE_CHECKING:
    import sqlite3

    from journal.config import Config
    from journal.services.ingestion import IngestionService
    from journal.services.jobs import JobRunner

log = logging.getLogger(__name__)

#: The first day a demo account shows. Pepys's 2026-01-01 is his Julian
#: 1664-12-29, so the account opens on the eve of the plague year.
FEED_START = date(2026, 1, 1)

#: Preference naming an account's diary.
CORPUS_PREFERENCE = "demo_corpus"

CORPORA: frozenset[str] = frozenset({"pepys", "dorothy"})

#: How a published diary entry is labelled, like an imported text file.
SOURCE_TYPE = "imported_text_file"


@dataclass(frozen=True)
class DueEntry:
    target_date: date
    source_key: str
    text: str


def entry_for(corpus: str, target: date) -> DueEntry | None:
    """The diary entry ``corpus`` publishes on ``target``, if any."""
    if corpus == "pepys":
        p = pepys_entry_for(target)
        return DueEntry(target, p.source_key, p.text) if p else None
    if corpus == "dorothy":
        d = dorothy_entry_for(target)
        return DueEntry(target, d.source_key, d.text) if d else None
    raise ValueError(f"unknown demo corpus {corpus!r}")


def corpus_of(conn: sqlite3.Connection, user_id: int) -> str | None:
    """The account's ``demo_corpus`` preference, or None when unset or unknown."""
    row = conn.execute(
        "SELECT value FROM user_preferences WHERE user_id = ? AND key = ?",
        (user_id, CORPUS_PREFERENCE),
    ).fetchone()
    if row is None:
        return None
    try:
        value = json.loads(row[0])
    except (TypeError, ValueError):
        value = row[0]
    return value if value in CORPORA else None


def latest_published(conn: sqlite3.Connection, user_id: int) -> date | None:
    """The latest diary day the account's ledger records, if any."""
    row = conn.execute(
        "SELECT MAX(target_date) FROM demo_feed_ledger WHERE user_id = ?", (user_id,)
    ).fetchone()
    return date.fromisoformat(row[0]) if row[0] else None


def gap_after(corpus: str, day: date, every_days: int) -> int:
    """Days from ``day`` to the diary's next turn: ``every_days``, varied so
    the entries are not evenly spaced (3 to 8 for the default 5).

    The range leans one day long, so the gaps average slightly more than
    ``every_days`` and varying them does not add entries, which cost money.
    Hashing the diary and the day gives the same answer every night, so the
    schedule needs no stored state and a restart cannot move it.
    """
    spread = every_days // 2
    if spread == 0:
        return every_days
    choices = 2 * spread + 2  # every_days - spread .. every_days + spread + 1
    digest = hashlib.sha256(f"{corpus}:{day.isoformat()}".encode()).digest()
    return every_days - spread + int.from_bytes(digest[:8]) % choices


def due_entries(
    conn: sqlite3.Connection,
    user_id: int,
    corpus: str,
    today: date,
    *,
    start: date = FEED_START,
    every_days: int = 1,
) -> list[DueEntry]:
    """The entries to publish up to ``today``, oldest first, about
    ``every_days`` days apart (see :func:`gap_after`).

    Counting starts at the latest published day, so days skipped before it
    stay skipped, even when ``every_days`` is lowered later. When the diary
    has nothing on the day its turn comes, that turn is skipped.
    """
    day = start
    latest = latest_published(conn, user_id)
    if latest is not None:
        day = max(start, latest + timedelta(days=gap_after(corpus, latest, every_days)))
    out: list[DueEntry] = []
    while day <= today:
        entry = entry_for(corpus, day)
        if entry is not None:
            out.append(entry)
        day += timedelta(days=gap_after(corpus, day, every_days))
    return out


def publish(
    conn: sqlite3.Connection,
    ingestion: IngestionService,
    job_runner: JobRunner,
    config: Config | None,
    *,
    user_id: int,
    entry: DueEntry,
) -> int:
    """Store one diary entry for the account, queue its jobs, record it.

    Returns the entry's id. The ledger row is written last. A crash in
    between leaves an entry the ledger does not know: the next cycle's
    restore removes it, or, during the first backfill (no snapshot yet),
    the next publish of that day finds it and adopts it instead of storing
    it twice. A copy left without chunks by a failed ingest is replaced.
    """
    day = entry.target_date.isoformat()
    same = (user_id, day, SOURCE_TYPE, entry.text.strip())
    # A row with no chunks is an ingest that failed half way (embeddings
    # down): remove it and store the day again.
    half_stored = conn.execute(
        "DELETE FROM entries WHERE user_id = ? AND entry_date = ? AND source_type = ?"
        " AND raw_text = ? AND chunk_count = 0",
        same,
    ).rowcount
    if half_stored:
        conn.commit()
        log.warning(
            "Demo feed: removed %d half-stored copy of %s (user %d)",
            half_stored,
            entry.source_key,
            user_id,
        )
    existing = conn.execute(
        "SELECT id FROM entries WHERE user_id = ? AND entry_date = ?"
        " AND source_type = ? AND raw_text = ? ORDER BY id LIMIT 1",
        same,
    ).fetchone()
    if existing is not None:
        entry_id = int(existing[0])
        log.warning(
            "Demo feed: user %d already holds %s as entry %d; recording it",
            user_id,
            entry.source_key,
            entry_id,
        )
    else:
        entry_id = ingestion.ingest_text(
            entry.text, day, SOURCE_TYPE, skip_mood=True, user_id=user_id
        ).id
        queue_text_followups(
            job_runner,
            config,
            entry_id=entry_id,
            user_id=user_id,
            caller=f"demo feed ({entry.source_key})",
        )
    conn.execute(
        "INSERT INTO demo_feed_ledger (user_id, target_date, source_key, entry_id)"
        " VALUES (?, ?, ?, ?)",
        (user_id, day, entry.source_key, entry_id),
    )
    conn.commit()
    log.info(
        "Demo feed: user %d gets %s on %s (entry %d)",
        user_id,
        entry.source_key,
        day,
        entry_id,
    )
    return entry_id


def requeue_lost_followups(
    conn: sqlite3.Connection,
    job_runner: JobRunner,
    config: Config | None,
    user_id: int,
) -> list[str]:
    """Queue extraction and mood scoring for the account's entries that lack them.

    A server restart cancels queued jobs, and the first backfill runs for
    hours, across deploys. Returns the job types queued (none on a normal
    night). A job that fails to queue is logged and tried again next cycle.
    """
    queued: list[str] = []
    stale = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE user_id = ? AND entity_extraction_stale = 1",
        (user_id,),
    ).fetchone()[0]
    if stale:
        try:
            job_runner.submit_entity_extraction({"stale_only": True}, user_id=user_id)
            queued.append("entity_extraction")
        except Exception:
            log.warning("Demo feed: could not re-queue extraction", exc_info=True)
    if config is not None and config.enable_mood_scoring:
        unscored = conn.execute(
            "SELECT COUNT(*) FROM entries e WHERE e.user_id = ? AND NOT EXISTS"
            " (SELECT 1 FROM mood_scores m WHERE m.entry_id = e.id)",
            (user_id,),
        ).fetchone()[0]
        if unscored:
            try:
                job_runner.submit_mood_backfill({"mode": "stale-only"}, user_id=user_id)
                queued.append("mood_backfill")
            except Exception:
                log.warning("Demo feed: could not re-queue mood scoring", exc_info=True)
    if queued:
        log.info(
            "Demo feed: user %d had %d unextracted entries; queued %s",
            user_id,
            stale,
            ", ".join(queued),
        )
    return queued
