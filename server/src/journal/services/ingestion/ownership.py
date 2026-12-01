"""Every write needs an owner.

A write path that is handed no user must fail, not fall back to user 1
(the owner): a new caller that forgot the user would otherwise write
into the owner's journal (finding F15, work unit W1).
"""

from __future__ import annotations


class MissingUserError(ValueError):
    """A write was asked to run without the user who owns its result."""


def require_user_id(user_id: int | None, action: str) -> int:
    """Return ``user_id`` when it names a user; raise otherwise.

    ``action`` completes the sentence "Couldn't …", e.g. ``"ingest the
    images"``, so the message says what failed and why. The message is
    shown in the job history when a background job is refused.
    """
    if user_id is None or isinstance(user_id, bool) or user_id < 1:
        raise MissingUserError(
            f"Couldn't {action}: no user was given, so the result would "
            "belong to no account. Sign in and try again; if this came "
            "from a script or job, pass the owning user's id."
        )
    return user_id
