"""``journal context import`` — copy a directory of context files into an account.

Context files used to be one directory for the whole server
(``OCR_CONTEXT_DIR``). They are per account now (``user_context_files``); this
command moves a directory's files into one account, once:

    journal context import --user-id 1 [--dir ./context]

Every ``*.md`` file except ``README.md`` becomes a context file named after
its stem; a file of the same name is replaced. Every file is checked (name,
UTF-8, size, the account's caps) before any is written, so a refused file
leaves the account unchanged. The writes are one per file: if one fails
partway, run the import again. The directory is only read, never changed.
``--dir`` defaults to ``OCR_CONTEXT_DIR``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

from journal.db.context_file_repository import (
    MAX_ACCOUNT_BYTES,
    MAX_FILE_BYTES,
    MAX_FILES,
    ContextFileError,
    SQLiteContextFileRepository,
    validate_name,
)
from journal.db.factory import ConnectionFactory
from journal.db.migrations import run_migrations
from journal.db.user_repository import SQLiteUserRepository

if TYPE_CHECKING:
    import argparse

    from journal.config import Config


def add_context_parser(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``journal context`` and its subcommands."""
    p_context = subparsers.add_parser("context", help="Per-account context files")
    context_sub = p_context.add_subparsers(dest="context_command", required=True)
    p_import = context_sub.add_parser(
        "import",
        help="Copy a directory's *.md files (not README.md) into one account.",
    )
    p_import.add_argument("--user-id", type=int, required=True, help="Account to fill.")
    p_import.add_argument(
        "--dir",
        type=Path,
        default=None,
        help="Directory to read (default: OCR_CONTEXT_DIR).",
    )


def cmd_context(args: argparse.Namespace, config: Config) -> None:
    """Run a ``journal context`` subcommand."""
    if args.context_command == "import":
        _import(args, config)


def _fail(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(1)


def _import(args: argparse.Namespace, config: Config) -> None:
    directory: Path | None = args.dir or config.ocr_context_dir
    if directory is None:
        _fail("No directory: pass --dir or set OCR_CONTEXT_DIR.")
        return
    if not directory.is_dir():
        _fail(f"{directory} is not a directory.")
        return

    factory = ConnectionFactory(config.db_path)
    run_migrations(factory.get())
    if SQLiteUserRepository(factory).get_user_by_id(args.user_id) is None:
        _fail(f"No user {args.user_id}.")
        return

    paths = sorted(
        p for p in directory.glob("*.md") if p.is_file() and p.name.lower() != "readme.md"
    )
    files: list[tuple[str, str]] = []
    for path in paths:
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            _fail(f"{path.name}: not UTF-8 text; save it as UTF-8 first.")
            return
        try:
            validate_name(path.stem)
        except ContextFileError as e:
            _fail(f"{path.name}: {e}")
            return
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            _fail(f"{path.name}: over {MAX_FILE_BYTES // 1024} KB; shorten it first.")
            return
        files.append((path.stem, content))

    repo = SQLiteContextFileRepository(factory)
    incoming = {name for name, _ in files}
    kept_files = [f for f in repo.list_files(args.user_id) if f.name not in incoming]
    if len(kept_files) + len(files) > MAX_FILES:
        _fail(f"These files would give the account more than {MAX_FILES} context files.")
        return
    kept = sum(len(f.content.encode("utf-8")) for f in kept_files)
    total = kept + sum(len(c.encode("utf-8")) for _, c in files)
    if total > MAX_ACCOUNT_BYTES:
        _fail(
            f"These files would bring the account to {total // 1024} KB; "
            f"the limit is {MAX_ACCOUNT_BYTES // 1024} KB."
        )
        return

    for name, content in files:
        repo.put_file(args.user_id, name, content)
    names = ", ".join(name for name, _ in files) or "none"
    print(
        f"Imported {len(files)} context files into user {args.user_id} "
        f"from {directory}: {names}."
    )
