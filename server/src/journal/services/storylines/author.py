"""Who the narrator writes about: the account's display name and pronouns.

The pronouns live in the ``author_pronouns`` user preference (``she``,
``he`` or ``they``); a user who has not chosen gets ``they``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, get_args

from journal.providers.storyline_narrator import AuthorPronouns, NarratorAuthor

if TYPE_CHECKING:
    from collections.abc import Callable

    from journal.db.user_repository import UserRepository

AUTHOR_PRONOUNS_KEY = "author_pronouns"
AUTHOR_PRONOUN_CHOICES: tuple[str, ...] = get_args(AuthorPronouns)


def author_resolver(user_repo: UserRepository) -> Callable[[int], NarratorAuthor]:
    """Return a function mapping a user id to that user's narrator author."""

    def resolve(user_id: int) -> NarratorAuthor:
        user = user_repo.get_user_by_id(user_id)
        if user is None:
            return NarratorAuthor()
        stored = user_repo.get_preference(user_id, AUTHOR_PRONOUNS_KEY)
        pronouns: AuthorPronouns = stored if stored in AUTHOR_PRONOUN_CHOICES else "they"
        return NarratorAuthor(name=user.display_name, pronouns=pronouns)

    return resolve
