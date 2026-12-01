"""The per-account "refreshing" switch (W16).

While a demo account's nightly maintenance runs, the auth middleware answers
that account's requests with 503 ``demo_refreshing``, except the two the
webapp needs to stay signed in (:data:`OPEN_WHILE_REFRESHING`). Every data
route closes and reopens together: the webapp's refreshing page probes
``GET /api/users/me/preferences`` and reloads when it answers, so a route
that reopened early would make it reload in a loop.

The gate also counts each account's requests in flight, so the maintenance
cycle can wait for a request that slipped in just before the close (a chat
reply, say) to finish before it restores anything.
"""

from __future__ import annotations

import threading
import time
from collections import Counter

#: Response body during the window. The webapp shows the same words.
DEMO_REFRESHING_BODY: dict[str, str] = {
    "error": "demo_refreshing",
    "message": "This demo is refreshing. Try again in a few minutes.",
}

#: Seconds a client should wait before asking again.
RETRY_AFTER_SECONDS = 60

#: ``(method, path)`` pairs that stay open while an account refreshes, so
#: the webapp's session check never mistakes a refresh for a sign-out.
OPEN_WHILE_REFRESHING: frozenset[tuple[str, str]] = frozenset(
    {("GET", "/api/auth/me"), ("POST", "/api/auth/logout")}
)


class DemoRefreshGate:
    """Which accounts are refreshing, and how many requests each has running."""

    def __init__(self) -> None:
        self._lock = threading.Condition()
        self._closed: set[int] = set()
        self._in_flight: Counter[int] = Counter()

    def close(self, user_id: int) -> None:
        """Refuse the account's requests from now on."""
        with self._lock:
            self._closed.add(user_id)

    def open(self, user_id: int) -> None:
        """Let the account's requests through again."""
        with self._lock:
            self._closed.discard(user_id)

    def is_closed(self, user_id: int) -> bool:
        with self._lock:
            return user_id in self._closed

    def try_enter(self, user_id: int) -> bool:
        """Count a request in, unless the account is closed.

        The check and the count happen under one lock, so once
        :meth:`close` returns no new request can start.
        """
        with self._lock:
            if user_id in self._closed:
                return False
            self._in_flight[user_id] += 1
            return True

    def leave(self, user_id: int) -> None:
        with self._lock:
            self._in_flight[user_id] -= 1
            if self._in_flight[user_id] <= 0:
                del self._in_flight[user_id]
            self._lock.notify_all()

    def in_flight(self, user_id: int) -> int:
        with self._lock:
            return self._in_flight[user_id]

    def wait_drained(self, user_id: int, timeout: float) -> bool:
        """Wait until the account has no request in flight. False on timeout."""
        deadline = time.monotonic() + timeout
        with self._lock:
            while self._in_flight[user_id] > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._lock.wait(remaining)
            return True
