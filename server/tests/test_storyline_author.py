"""The narrator's author comes from the account: display name and pronouns (W11)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from journal.db.user_repository import SQLiteUserRepository
from journal.providers.storyline_narrator import NarratorAuthor
from journal.services.storylines.author import (
    AUTHOR_PRONOUNS_KEY,
    author_resolver,
)

if TYPE_CHECKING:
    from journal.db.factory import ConnectionFactory


@pytest.fixture
def user_repo(factory: ConnectionFactory) -> SQLiteUserRepository:
    return SQLiteUserRepository(factory)


def test_author_is_the_display_name_and_chosen_pronouns(
    user_repo: SQLiteUserRepository,
) -> None:
    user = user_repo.create_user("dorothy@example.com", "Dorothy Wordsworth")
    user_repo.set_preference(user.id, AUTHOR_PRONOUNS_KEY, "she")
    assert author_resolver(user_repo)(user.id) == NarratorAuthor(
        name="Dorothy Wordsworth", pronouns="she",
    )


def test_pronouns_default_to_they(user_repo: SQLiteUserRepository) -> None:
    user = user_repo.create_user("sam@example.com", "Samuel Pepys")
    assert author_resolver(user_repo)(user.id) == NarratorAuthor(
        name="Samuel Pepys", pronouns="they",
    )


def test_an_unrecognised_stored_value_falls_back_to_they(
    user_repo: SQLiteUserRepository,
) -> None:
    user = user_repo.create_user("a@example.com", "A")
    user_repo.set_preference(user.id, AUTHOR_PRONOUNS_KEY, "xe")
    assert author_resolver(user_repo)(user.id).pronouns == "they"


def test_an_unknown_user_gets_no_name(user_repo: SQLiteUserRepository) -> None:
    assert author_resolver(user_repo)(999) == NarratorAuthor()


def test_each_user_gets_their_own_author(user_repo: SQLiteUserRepository) -> None:
    john = user_repo.create_user("john@example.com", "John")
    dorothy = user_repo.create_user("d@example.com", "Dorothy Wordsworth")
    user_repo.set_preference(john.id, AUTHOR_PRONOUNS_KEY, "he")
    user_repo.set_preference(dorothy.id, AUTHOR_PRONOUNS_KEY, "she")
    resolve = author_resolver(user_repo)
    assert resolve(john.id) == NarratorAuthor(name="John", pronouns="he")
    assert resolve(dorothy.id) == NarratorAuthor(name="Dorothy Wordsworth", pronouns="she")
