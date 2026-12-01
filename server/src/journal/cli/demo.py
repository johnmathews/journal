"""``journal demo`` — operating the demo accounts (W16, W18).

``journal demo set-corpus --user-id N {pepys,dorothy}`` names the diary a demo
account is fed from (the ``demo_corpus`` preference). The account must already
be a demo account (``journal users set-demo``).

``journal demo run-now --user-id N`` asks the running server to run one
maintenance cycle for the account now (restore, publish the due entries,
snapshot). The cycle runs inside the server, never in this process, so it
goes through ``POST /api/admin/demo/run-now`` with an admin's API key from
the ``JOURNAL_API_KEY`` environment variable.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository
from journal.services.demo.feed import CORPORA, CORPUS_PREFERENCE

if TYPE_CHECKING:
    import argparse

    from journal.config import Config


def add_demo_parser(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``journal demo`` and its subcommands."""
    p_demo = subparsers.add_parser("demo", help="Operate the demo accounts")
    demo_sub = p_demo.add_subparsers(dest="demo_command", required=True)
    p_corpus = demo_sub.add_parser(
        "set-corpus", help="Name the diary a demo account is fed from."
    )
    p_corpus.add_argument("--user-id", type=int, required=True, help="Demo account.")
    p_corpus.add_argument("corpus", choices=sorted(CORPORA))
    p_run = demo_sub.add_parser(
        "run-now",
        help=(
            "Ask the running server to run one maintenance cycle for a demo "
            "account now. Needs an admin API key in JOURNAL_API_KEY."
        ),
    )
    p_run.add_argument("--user-id", type=int, required=True, help="Demo account.")
    p_run.add_argument(
        "--url",
        default=None,
        help="The server's base URL (default: http://127.0.0.1:$MCP_PORT).",
    )


def cmd_demo(args: argparse.Namespace, config: Config) -> None:
    """Run a ``journal demo`` subcommand."""
    if args.demo_command == "set-corpus":
        _set_corpus(config, args.user_id, args.corpus)
    elif args.demo_command == "run-now":
        _run_now(args.url or f"http://127.0.0.1:{config.mcp_port}", args.user_id)


def _fail(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(1)


def _set_corpus(config: Config, user_id: int, corpus: str) -> None:
    factory = ConnectionFactory(config.db_path)
    run_migrations(factory.get())
    repo = SQLiteUserRepository(factory)
    user = repo.get_user_by_id(user_id)
    if user is None:
        _fail(f"No user {user_id}.")
        return
    if not user.is_demo:
        _fail(
            f"User {user_id} ({user.email}) is not a demo account. "
            f"Run: journal users set-demo --user-id {user_id}"
        )
        return
    repo.set_preference(user_id, CORPUS_PREFERENCE, corpus)
    print(f"User {user_id} ({user.display_name}) is now fed from the {corpus} diary.")


def _run_now(base_url: str, user_id: int) -> None:
    key = os.environ.get("JOURNAL_API_KEY", "").strip()
    if not key:
        _fail("Set JOURNAL_API_KEY to an admin's API key (Settings → API keys).")
        return
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/admin/demo/run-now",
        data=json.dumps({"user_id": user_id}).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:  # noqa: S310 — operator-given URL
            json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read()).get("message", exc.reason)
        except ValueError:
            message = exc.reason
        _fail(f"The server refused ({exc.code}): {message}")
        return
    except urllib.error.URLError as exc:
        _fail(f"Could not reach the server at {base_url}: {exc.reason}")
        return
    print(
        f"Queued a maintenance cycle for user {user_id}. The server log shows its "
        "progress; the account answers 503 \"refreshing\" until it ends."
    )
