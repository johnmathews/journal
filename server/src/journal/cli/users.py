"""``journal users`` — account flags an operator sets from the shell.

``journal users set-demo --user-id N [--off]`` marks an account as a shared
demo login (``users.is_demo``), with the same rule as
``PATCH /api/admin/users/{id}``: an admin account is never a demo account.
"""

from __future__ import annotations

import sqlite3
import sys
from typing import TYPE_CHECKING

from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository

if TYPE_CHECKING:
    import argparse

    from journal.config import Config


def add_users_parser(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``journal users`` and its subcommands."""
    p_users = subparsers.add_parser("users", help="Account flags (demo accounts)")
    users_sub = p_users.add_subparsers(dest="users_command", required=True)
    p_set_demo = users_sub.add_parser(
        "set-demo",
        help=(
            "Mark a user as a shared demo account: account settings lock and "
            "wrong passwords never lock the login."
        ),
    )
    p_set_demo.add_argument("--user-id", type=int, required=True, help="User to change.")
    p_set_demo.add_argument(
        "--off", action="store_true", help="Make the user a normal account again."
    )


def cmd_users(args: argparse.Namespace, config: Config) -> None:
    """Run a ``journal users`` subcommand."""
    factory = ConnectionFactory(config.db_path)
    run_migrations(factory.get())
    repo = SQLiteUserRepository(factory)

    if args.users_command == "set-demo":
        _set_demo(repo, args.user_id, on=not args.off)


def _set_demo(repo: SQLiteUserRepository, user_id: int, *, on: bool) -> None:
    user = repo.get_user_by_id(user_id)
    if user is None:
        print(f"No user {user_id}.", file=sys.stderr)
        sys.exit(1)
    if on and user.is_admin:
        print(
            f"User {user_id} ({user.email}) is an admin; an admin account cannot be "
            "a demo account.",
            file=sys.stderr,
        )
        sys.exit(1)
    try:
        repo.update_user(user_id, is_demo=on)
    except sqlite3.IntegrityError:
        # The users triggers (migration 0039) refuse admin + demo, even if the
        # account became an admin after the check above.
        print(f"User {user_id} is now an admin; not changed.", file=sys.stderr)
        sys.exit(1)
    if on:
        print(f"User {user_id} ({user.email}) is now a demo account.")
    else:
        print(f"User {user_id} ({user.email}) is no longer a demo account.")
