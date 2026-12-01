"""Password policy for register and reset (W6, F20)."""

from __future__ import annotations

import pytest

from journal.services.password_policy import (
    COMMON_MESSAGE,
    LENGTH_MESSAGE,
    PERSONAL_MESSAGE,
    common_passwords,
    password_problem,
)


def test_a_strong_password_passes() -> None:
    assert password_problem("tidal-orchard-1665", email="a@b.example", display_name="A") is None


@pytest.mark.parametrize("pw", ["short", "x" * 7, "y" * 1025])
def test_length_is_still_enforced(pw: str) -> None:
    assert password_problem(pw, email="a@b.example", display_name="A") == LENGTH_MESSAGE


@pytest.mark.parametrize("pw", ["password", "PASSWORD", "12345678", "iloveyou", "Password1"])
def test_common_passwords_are_refused(pw: str) -> None:
    assert password_problem(pw, email="a@b.example", display_name="A") == COMMON_MESSAGE


@pytest.mark.parametrize(
    ("pw", "email", "name"),
    [
        ("pepys-was-here-1", "pepys@demo.example", "Samuel Pepys"),
        ("xx-Samuel-xx-99", "s@demo.example", "Samuel Pepys"),
        ("samuelpepys1660", "s@demo.example", "Samuel Pepys"),
        ("my.dorothy.2026", "dorothy.w@demo.example", "Dorothy Wordsworth"),
    ],
)
def test_passwords_containing_the_email_or_name_are_refused(
    pw: str, email: str, name: str
) -> None:
    assert password_problem(pw, email=email, display_name=name) == PERSONAL_MESSAGE


def test_short_name_parts_do_not_count() -> None:
    """Three letters or fewer match too much ("ann" is in "planning")."""
    assert (
        password_problem("planning-river-77", email="ann@x.example", display_name="Ann Lee")
        is None
    )


def test_bundled_list_is_loaded_and_lowercase() -> None:
    words = common_passwords()
    assert len(words) > 2000
    assert "password" in words
    assert all(w == w.lower() and len(w) >= 8 for w in words)
