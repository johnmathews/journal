"""The demo accounts' nightly maintenance cycle (W16, plan decision D3).

Once a night, for each demo account (``users.is_demo = 1`` with a
``demo_corpus`` preference), one cycle:

1. closes the account (:class:`~journal.services.demo.gate.DemoRefreshGate`:
   its requests get 503 "refreshing") and waits for requests already
   running to finish;
2. waits for the account's queued and running jobs;
3. restores last night's snapshot, which undoes every visitor change;
4. syncs the account's glossary from the seeds (W17);
5. publishes the diary entries that are due (about one every
   ``DEMO_FEED_EVERY_DAYS`` days, so none on most nights), oldest first,
   waiting for each one's follow-up jobs (mood, extraction, storyline
   checks), then re-queues those jobs for any entry a restart left without
   them;
6. creates any seed storyline the account lacks, and waits for its
   bootstrap;
7. writes the new snapshot and reopens the account.

The first cycle finds no snapshot, so step 5 is the backfill from
``DEMO_FEED_START``. A cycle that cannot finish (jobs still running after the
timeout, an error, a restart) writes no snapshot; the next cycle restores the
old one and publishes the same days again, because the ledger is restored
with the entries. A cycle that fails after its restore began leaves a marker
(:meth:`SnapshotStore.mark_in_progress`) and is retried every
``retry_delay_s``, so a half-restored account is repaired within minutes.

Everything runs on one daemon thread inside the server process, so storyline
work stays single-writer and visitors' sessions survive. ``run-now``
requests (the admin route) run straight away, and so do, at startup, accounts
with no snapshot (a backfill to start or resume), with an unfinished cycle,
or whose snapshot predates the last nightly run.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Literal, Protocol

from journal.services.demo.feed import (
    FEED_START,
    corpus_of,
    due_entries,
    publish,
    requeue_lost_followups,
)
from journal.services.demo.snapshot import restore_snapshot, take_snapshot
from journal.services.fitness.scheduler import next_fire_after

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable

    from journal.config import Config
    from journal.services.demo.gate import DemoRefreshGate
    from journal.services.demo.snapshot import SnapshotStore
    from journal.services.ingestion import IngestionService
    from journal.services.jobs import JobRunner
    from journal.vectorstore.store import VectorStore

log = logging.getLogger(__name__)

_POLL_SLICE = 60.0  # seconds; longest the loop sleeps before re-checking


class DemoSeeder(Protocol):
    """W17's seeds, applied by the cycle (see :mod:`.seeds`)."""

    def sync_context_files(self, user_id: int, corpus: str) -> None: ...

    def ensure_storylines(self, user_id: int, corpus: str) -> int: ...


@dataclass(frozen=True)
class MaintenanceSettings:
    hour: int = 3
    """Local hour the nightly cycle starts (the server process's time zone)."""
    job_timeout_s: float = 900.0
    """Longest wait for an account's jobs to finish, before or after a publish."""
    drain_timeout_s: float = 120.0
    """Longest wait for requests that were running when the account closed."""
    publish_interval_s: float = 60.0
    """Shortest gap between two published entries (throttles the backfill)."""
    job_poll_s: float = 2.0
    feed_start: date = FEED_START
    """First day the account shows (``DEMO_FEED_START``)."""
    feed_every_days: int = 1
    """Average days between two published entries (``DEMO_FEED_EVERY_DAYS``)."""
    retry_delay_s: float = 600.0
    """Wait before retrying a cycle that failed after its restore began."""


@dataclass
class CycleResult:
    user_id: int
    status: Literal["done", "skipped", "aborted"]
    reason: str = ""
    restored: bool = False
    published: list[str] = field(default_factory=list)
    storylines_created: int = 0


class DemoMaintenance:
    """Runs the cycle for each demo account, nightly and on request."""

    def __init__(
        self,
        *,
        connection: Callable[[], sqlite3.Connection],
        vector_store: VectorStore,
        ingestion: IngestionService,
        job_runner: JobRunner,
        config: Config | None,
        gate: DemoRefreshGate,
        store: SnapshotStore,
        seeder: DemoSeeder | None = None,
        on_data_changed: Callable[[int], None] | None = None,
        settings: MaintenanceSettings | None = None,
        enabled: bool = True,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._conn = connection
        self._vectors = vector_store
        self._ingestion = ingestion
        self._jobs = job_runner
        self._config = config
        self._gate = gate
        self._store = store
        self._seeder = seeder
        self._on_data_changed = on_data_changed
        self._settings = settings or MaintenanceSettings()
        self._enabled = enabled
        self._clock: Callable[[], datetime] = clock or datetime.now
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._queue: deque[int] = deque()
        self._current: int | None = None
        # When each account's unfinished cycle was last retried (epoch s).
        self._last_retry: dict[int, float] = {}
        self._thread: threading.Thread | None = None

    # ── Accounts ──────────────────────────────────────────────────────

    def demo_user_ids(self) -> list[int]:
        rows = self._conn().execute(
            "SELECT id FROM users WHERE is_demo = 1 AND is_active = 1 ORDER BY id"
        )
        return [int(r[0]) for r in rows]

    def _is_demo(self, user_id: int) -> bool:
        row = self._conn().execute(
            "SELECT is_demo FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        return bool(row and row[0])

    def active_job_count(self, user_id: int) -> int:
        conn = self._conn()
        conn.commit()  # end any read transaction, so the count is current
        row = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE user_id = ?"
            " AND status IN ('queued', 'running')",
            (user_id,),
        ).fetchone()
        return int(row[0])

    def wait_for_jobs(self, user_id: int, timeout: float) -> bool:
        """Wait until the account has no queued or running job. False on timeout."""
        deadline = time.monotonic() + timeout
        while self.active_job_count(user_id) > 0:
            if self._stop.is_set() or time.monotonic() >= deadline:
                return False
            self._stop.wait(self._settings.job_poll_s)
        return True

    # ── One cycle ─────────────────────────────────────────────────────

    def run_cycle(self, user_id: int) -> CycleResult:
        """Run the whole cycle for one account. Never raises for a refusal."""
        if not self._is_demo(user_id):
            log.warning("Demo maintenance: user %d is not a demo account; skipped", user_id)
            return CycleResult(user_id, "skipped", "not a demo account")
        corpus = corpus_of(self._conn(), user_id)
        if corpus is None:
            log.warning("Demo maintenance: user %d has no demo_corpus; skipped", user_id)
            return CycleResult(user_id, "skipped", "no demo_corpus preference")

        s = self._settings
        result = CycleResult(user_id, "done")
        log.info("Demo maintenance: user %d (%s) closing for the cycle", user_id, corpus)
        self._gate.close(user_id)
        try:
            if not self._gate.wait_drained(user_id, s.drain_timeout_s):
                return self._abort(result, "visitor requests still running")
            if not self.wait_for_jobs(user_id, s.job_timeout_s):
                return self._abort(result, "jobs still running before the restore")

            # From here on the account changes. The marker stays until the
            # cycle completes, so a failure or a restart is retried.
            self._store.mark_in_progress(user_id)
            snap = self._store.load(user_id)
            if snap is not None:
                restore_snapshot(self._conn(), self._vectors, snap)
                result.restored = True

            if self._seeder is not None:
                self._seeder.sync_context_files(user_id, corpus)

            today = self._clock().date()
            last_publish = 0.0
            for entry in due_entries(
                self._conn(),
                user_id,
                corpus,
                today,
                start=s.feed_start,
                every_days=s.feed_every_days,
            ):
                gap = s.publish_interval_s - (time.monotonic() - last_publish)
                if result.published and gap > 0 and self._stop.wait(gap):
                    return self._abort(result, "server stopping")
                if self._stop.is_set():
                    return self._abort(result, "server stopping")
                last_publish = time.monotonic()
                publish(
                    self._conn(),
                    self._ingestion,
                    self._jobs,
                    self._config,
                    user_id=user_id,
                    entry=entry,
                )
                result.published.append(entry.target_date.isoformat())
                if not self.wait_for_jobs(user_id, s.job_timeout_s):
                    return self._abort(result, f"jobs for {entry.source_key} still running")

            if requeue_lost_followups(
                self._conn(), self._jobs, self._config, user_id
            ) and not self.wait_for_jobs(user_id, s.job_timeout_s):
                return self._abort(result, "re-queued follow-up jobs still running")

            if self._seeder is not None:
                result.storylines_created = self._seeder.ensure_storylines(user_id, corpus)
                if result.storylines_created and not self.wait_for_jobs(
                    user_id, s.job_timeout_s
                ):
                    return self._abort(result, "storyline bootstraps still running")

            self._store.save(take_snapshot(self._conn(), self._vectors, user_id))
            self._store.clear_in_progress(user_id)
            log.info(
                "Demo maintenance: user %d done (restored=%s, published=%d, "
                "storylines created=%d)",
                user_id,
                result.restored,
                len(result.published),
                result.storylines_created,
            )
            return result
        finally:
            if (result.restored or result.published) and self._on_data_changed:
                self._on_data_changed(user_id)
            self._gate.open(user_id)

    @staticmethod
    def _abort(result: CycleResult, reason: str) -> CycleResult:
        log.error(
            "Demo maintenance: user %d cycle aborted (%s) after publishing %d; "
            "no snapshot written; retried later if the restore had begun",
            result.user_id,
            reason,
            len(result.published),
        )
        result.status = "aborted"
        result.reason = reason
        return result

    # ── Requests and the daemon thread ────────────────────────────────

    def request_run(self, user_id: int) -> bool:
        """Queue a cycle for the account. False if one is queued or running."""
        with self._lock:
            if user_id == self._current or user_id in self._queue:
                return False
            self._queue.append(user_id)
        self._wake.set()
        return True

    def _next_request(self) -> int | None:
        with self._lock:
            if not self._queue:
                return None
            self._current = self._queue.popleft()
            return self._current

    def _finish_request(self) -> None:
        with self._lock:
            self._current = None

    def queue_startup_accounts(self) -> list[int]:
        """Queue, at startup, every demo account that needs a cycle now.

        That is an account with no snapshot yet (the backfill to start or
        resume), one whose last cycle never finished (the process died during
        it), and one whose snapshot predates the last nightly run (the server
        was down at that hour).
        """
        last_run = (
            next_fire_after(self._clock(), hour=self._settings.hour) - timedelta(days=1)
        ).timestamp()
        queued: list[int] = []
        for uid in self.demo_user_ids():
            saved = self._store.saved_at(uid)
            due = (
                saved is None
                or self._store.in_progress_since(uid) is not None
                or saved < last_run
            )
            if due and self.request_run(uid):
                queued.append(uid)
        if queued:
            log.info("Demo maintenance: running a cycle at startup for users %s", queued)
        return queued

    def queue_retries(self) -> list[int]:
        """Queue each account whose last cycle failed after its restore began,
        once ``retry_delay_s`` has passed since that cycle started and since
        the last retry. A retry that cannot run (the account lost its corpus)
        leaves the marker untouched, so without the second clock the daemon
        would re-queue it on every pass."""
        now = time.time()
        queued: list[int] = []
        for uid in self.demo_user_ids():
            since = self._store.in_progress_since(uid)
            if since is None:
                self._last_retry.pop(uid, None)
                continue
            last = max(since, self._last_retry.get(uid, 0.0))
            if now - last >= self._settings.retry_delay_s and self.request_run(uid):
                self._last_retry[uid] = now
                queued.append(uid)
        if queued:
            log.warning("Demo maintenance: retrying the unfinished cycle of users %s", queued)
        return queued

    def drain_requests(self) -> list[CycleResult]:
        """Run every queued cycle now, on the calling thread."""
        results: list[CycleResult] = []
        while not self._stop.is_set():
            uid = self._next_request()
            if uid is None:
                break
            try:
                results.append(self.run_cycle(uid))
            except Exception:  # noqa: BLE001 — one account must not stop the rest
                log.exception("Demo maintenance: cycle for user %d failed", uid)
            finally:
                self._finish_request()
        return results

    def start(self) -> None:
        """Start the daemon thread (no-op if disabled)."""
        if not self._enabled:
            log.info("Demo maintenance disabled (DEMO_FEED_ENABLED=false)")
            return
        self._thread = threading.Thread(
            target=self._run, name="demo-maintenance", daemon=True
        )
        self._thread.start()

    def stop(self, *, timeout: float = 5.0) -> None:
        """Signal stop and join. Idempotent; safe before start()."""
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        hour = self._settings.hour
        log.info("Demo maintenance started (nightly at %02d:00)", hour)
        try:
            self.queue_startup_accounts()
        except Exception:  # noqa: BLE001 — keep the thread for the nightly run
            log.exception("Demo maintenance: could not list demo accounts")
        next_fire = next_fire_after(self._clock(), hour=hour)
        while not self._stop.is_set():
            if self._clock() >= next_fire:
                try:
                    for uid in self.demo_user_ids():
                        self.request_run(uid)
                except Exception:  # noqa: BLE001
                    log.exception("Demo maintenance: could not list demo accounts")
                next_fire = next_fire_after(self._clock(), hour=hour)
            try:
                self.queue_retries()
            except Exception:  # noqa: BLE001
                log.exception("Demo maintenance: could not check for retries")
            self.drain_requests()
            remaining = (next_fire - self._clock()).total_seconds()
            self._wake.wait(min(_POLL_SLICE, max(0.0, remaining)))
            self._wake.clear()
