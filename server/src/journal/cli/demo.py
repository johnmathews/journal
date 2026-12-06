"""``journal demo`` — operating the demo accounts (W16, W18).

``journal demo set-corpus --user-id N {pepys,dorothy}`` names the diary a demo
account is fed from (the ``demo_corpus`` preference). The account must already
be a demo account (``journal users set-demo``).

``journal demo run-now --user-id N`` asks the running server to run one
maintenance cycle for the account now (restore, publish the due entries,
snapshot). The cycle runs inside the server, never in this process, so it
goes through ``POST /api/admin/demo/run-now`` with an admin's API key from
the ``JOURNAL_API_KEY`` environment variable.

``journal demo rebuild-entities --user-id N`` deletes every entity of a demo
account and extracts its entries again, after an extraction fix. Dry run by
default; ``--apply`` does it (one model call per entry); ``--resume``
extracts only the entries a cut-off run left. It then re-anchors the seed
storylines and saves a new snapshot (``services/demo/rebuild.py``).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

from journal.cli._services import build_services
from journal.cli.entities import _resnapshot_demo_accounts
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.storyline_repository import SQLiteStorylineRepository
from journal.db.user_repository import SQLiteUserRepository
from journal.services.demo.feed import CORPORA, CORPUS_PREFERENCE, corpus_of
from journal.services.demo.rebuild import (
    count_account,
    reanchor_seed_storylines,
    stale_entry_ids,
    wipe_entities,
)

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


    p_rebuild = demo_sub.add_parser(
        "rebuild-entities",
        help=(
            "Delete every entity of a demo account and extract its entries "
            "again (after an extraction fix). Dry run by default."
        ),
    )
    p_rebuild.add_argument("--user-id", type=int, required=True, help="Demo account.")
    mode = p_rebuild.add_mutually_exclusive_group()
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Delete and re-extract (one model call per entry).",
    )
    mode.add_argument(
        "--resume",
        action="store_true",
        help="Extract only the entries a cut-off run left; delete nothing.",
    )


def cmd_demo(args: argparse.Namespace, config: Config) -> None:
    """Run a ``journal demo`` subcommand."""
    if args.demo_command == "set-corpus":
        _set_corpus(config, args.user_id, args.corpus)
    elif args.demo_command == "run-now":
        _run_now(args.url or f"http://127.0.0.1:{config.mcp_port}", args.user_id)
    elif args.demo_command == "rebuild-entities":
        _rebuild_entities(config, args.user_id, apply=args.apply, resume=args.resume)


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


def _rebuild_entities(config: Config, user_id: int, *, apply: bool, resume: bool) -> None:
    factory = ConnectionFactory(config.db_path)
    conn = factory.get()
    run_migrations(conn)
    corpus = corpus_of(conn, user_id)
    if corpus is None:
        _fail(
            f"User {user_id} is not a demo account with a diary. "
            f"Run: journal demo set-corpus --user-id {user_id} <corpus>"
        )
        return
    before = count_account(conn, user_id)
    print(
        f"User {user_id} ({corpus}): {before.entities} entities, {before.mentions} mentions, "
        f"{before.entries} entries ({before.stale_entries} not yet extracted), "
        f"{before.storylines} storylines."
    )
    if not apply and not resume:
        print(
            "Dry run: nothing changed. --apply deletes every entity of the account and "
            "extracts each entry again (one model call per entry); --resume extracts "
            "only the entries a cut-off run left."
        )
        return
    if apply:
        print(f"Deleted {wipe_entities(conn, user_id)} entities.", flush=True)

    _, _, extraction = build_services(config)
    todo = stale_entry_ids(conn, user_id)
    print(f"Extracting {len(todo)} entries, oldest first.", flush=True)
    failed: list[int] = []
    for n, entry_id in enumerate(todo, 1):
        try:
            extraction.extract_from_entry(entry_id)
        except Exception as exc:  # noqa: BLE001 — one bad entry must not stop the rest
            failed.append(entry_id)
            print(f"  [{n}/{len(todo)}] entry {entry_id} failed: {exc}", flush=True)
            continue
        print(f"  [{n}/{len(todo)}] entry {entry_id}", flush=True)

    for name, anchors in reanchor_seed_storylines(
        conn, SQLiteStorylineRepository(factory), user_id, corpus
    ).items():
        if anchors:
            print(f"Storyline {name!r} now anchored on entities {anchors}.")
        else:
            print(f"Storyline {name!r}: no entity matches its anchors; left as it was.")

    after = count_account(conn, user_id)
    print(f"Now {after.entities} entities and {after.mentions} mentions.")
    _resnapshot_demo_accounts(config, conn, [user_id])
    if failed:
        print(
            "Failed: entry " + ", ".join(str(i) for i in failed) + ". They stay marked "
            "for extraction: run again with --resume, or the nightly cycle queues them."
        )
