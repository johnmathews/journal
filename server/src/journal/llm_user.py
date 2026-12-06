"""Who an Anthropic call is for: the ``metadata.user_id`` it carries.

The home server's LLM gateway counts usage per app and per person, and learns
the person from the Messages API's own ``metadata.user_id``. Journal sends an
opaque id there: the user's database id as a string, :data:`DEMO_LLM_USER` for
a demo account, and nothing at all when no user is behind the call (a
maintenance thread, a CLI command). Never a name or an email address: Anthropic
asks for no personal information in that field.

Providers are built once and shared by every user, so the id rides on a
:class:`contextvars.ContextVar`, the same way :mod:`journal.services.usage`
attributes tokens to jobs. Two boundaries set it:

* :class:`journal.auth.RequireAuthMiddleware`, for every authenticated REST
  and MCP request (``asyncio.to_thread`` copies the context into the
  ``handler`` bodies);
* :func:`journal.services.jobs.run_job.run_job`, for every background job,
  from the job row's ``user_id``.

Each ``messages.create`` passes ``**llm_metadata()``; a test fails on any
that does not (``tests/test_llm_user.py``).
"""

from __future__ import annotations

import contextlib
import contextvars
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Iterator

#: The id a demo account's calls carry, whichever demo account it is.
DEMO_LLM_USER: Final[str] = "demo"

_current: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "journal_llm_user", default=None,
)


def llm_user_id(user_id: int | None, *, is_demo: bool = False) -> str | None:
    """The opaque id for ``user_id``: its database id, ``demo``, or ``None``."""
    if is_demo:
        return DEMO_LLM_USER
    return None if user_id is None else str(user_id)


@contextlib.contextmanager
def llm_user_scope(user_id: int | None, *, is_demo: bool = False) -> Iterator[str | None]:
    """Attribute every Anthropic call in the block to ``user_id``.

    ``None`` clears it for the block, so a call made inside sends no
    metadata. The previous value comes back on exit.
    """
    value = llm_user_id(user_id, is_demo=is_demo)
    token = _current.set(value)
    try:
        yield value
    finally:
        _current.reset(token)


def llm_metadata() -> dict[str, dict[str, str]]:
    """Keyword arguments for ``messages.create``: the current user's id, or nothing.

    ``{"metadata": {"user_id": ...}}`` inside a user's scope, ``{}`` outside
    one, so a call with no user sends no ``metadata`` field at all.
    """
    value = _current.get()
    return {} if value is None else {"metadata": {"user_id": value}}
