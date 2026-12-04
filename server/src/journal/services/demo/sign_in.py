"""Which demo accounts the sign-in page offers, for "Try the demo".

A visitor opens a demo account with one click and no password
(``POST /api/auth/demo``). The account is named by its diary, the
``demo_corpus`` preference, never by id or email, so the webapp needs to
know nothing about how the accounts were made. ``docs/demo-accounts.md``
at the repo root describes the accounts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from journal.services.demo.feed import CORPORA, CORPUS_PREFERENCE

if TYPE_CHECKING:
    from journal.db.user_repository import UserRepository
    from journal.models import User

#: The order the sign-in page lists the diaries in. A corpus missing here
#: still appears, after these, in name order.
SIGN_IN_ORDER: tuple[str, ...] = ("pepys", "dorothy")


@dataclass(frozen=True)
class DemoAccount:
    corpus: str
    user: User


def demo_accounts(user_repo: UserRepository) -> list[DemoAccount]:
    """One usable demo account per diary, in :data:`SIGN_IN_ORDER`.

    Usable means active, verified, ``is_demo`` and naming a known diary.
    When two accounts name the same diary the lowest id wins.
    """
    found: dict[str, User] = {}
    for user, corpus in user_repo.list_usable_demo_users(CORPUS_PREFERENCE):
        if isinstance(corpus, str) and corpus in CORPORA and corpus not in found:
            found[corpus] = user
    order = [c for c in SIGN_IN_ORDER if c in found]
    order += sorted(c for c in found if c not in SIGN_IN_ORDER)
    return [DemoAccount(corpus=c, user=found[c]) for c in order]


def demo_account_for(user_repo: UserRepository, corpus: str) -> User | None:
    """The account "Try the demo" opens for ``corpus``, or None."""
    for account in demo_accounts(user_repo):
        if account.corpus == corpus:
            return account.user
    return None
