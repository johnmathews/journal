"""Password policy for new passwords: register and reset (W6, F20).

A password must be 8 to 1024 characters, must not be one of the ~2,000
common passwords of that length bundled in ``resources/common-passwords.txt``
(compared case-insensitively), and must not contain the email's local part
or a part of the display name of four letters or more.

The policy applies only when a password is chosen. Login never checks it, so
an existing weak password keeps working until its owner changes it.
"""

from __future__ import annotations

import re
from functools import cache
from importlib import resources

LENGTH_MESSAGE = "Password must be between 8 and 1024 characters"
COMMON_MESSAGE = "Choose a less common password."
PERSONAL_MESSAGE = "Choose a password that does not contain your email or name."

_MIN_LENGTH = 8
_MAX_LENGTH = 1024
# Name parts this short match too much ("ann" is in "planning").
_MIN_PERSONAL_PART = 4


@cache
def common_passwords() -> frozenset[str]:
    """The bundled common-password list, lowercased."""
    text = (
        resources.files("journal")
        .joinpath("resources/common-passwords.txt")
        .read_text(encoding="utf-8")
    )
    return frozenset(
        line.strip().lower()
        for line in text.splitlines()
        if line.strip() and not line.startswith("#")
    )


def _personal_parts(email: str, display_name: str) -> list[str]:
    local = email.split("@", 1)[0].lower()
    words = [w for w in re.split(r"[^a-z0-9]+", display_name.lower()) if w]
    parts = [local, *re.split(r"[^a-z0-9]+", local), *words, "".join(words)]
    return [p for p in parts if len(p) >= _MIN_PERSONAL_PART]


def password_problem(password: str, *, email: str, display_name: str) -> str | None:
    """The message to show when ``password`` is not allowed, else ``None``."""
    if not _MIN_LENGTH <= len(password) <= _MAX_LENGTH:
        return LENGTH_MESSAGE
    lowered = password.lower()
    if lowered in common_passwords():
        return COMMON_MESSAGE
    if any(part in lowered for part in _personal_parts(email, display_name)):
        return PERSONAL_MESSAGE
    return None
