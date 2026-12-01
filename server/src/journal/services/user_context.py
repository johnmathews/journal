"""Each account's context files, composed for OCR and transcription.

An account's context files (``user_context_files``) are composed into one
markdown blob, each file under a ``# <name>`` heading, in name order — the
same blob the server used to build from its single ``OCR_CONTEXT_DIR``, so an
account whose files were imported from that directory sends byte-for-byte the
same prompt as before.

The blob is read on every OCR and transcription call. That is a SQLite read
of at most 100 KB next to a call that takes seconds, and it means an edit
reaches the next upload with no reload and no cache to go stale.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path

    from journal.db.context_file_repository import SQLiteContextFileRepository


log = logging.getLogger(__name__)


def warn_if_not_imported(repo: SQLiteContextFileRepository, old_dir: Path | None) -> bool:
    """Log a warning while ``OCR_CONTEXT_DIR`` holds files no account has.

    Context files used to be read from that directory; now nobody reads it
    until ``journal context import`` copies it into an account. Until then
    OCR and transcription run without a glossary, silently. Returns whether
    it warned.
    """
    if old_dir is None or not old_dir.is_dir() or repo.any_files():
        return False
    count = sum(1 for p in old_dir.glob("*.md") if p.name.lower() != "readme.md")
    if count == 0:
        return False
    log.warning(
        "OCR_CONTEXT_DIR (%s) has %d file%s but no account has context files, "
        "so OCR and transcription run without a glossary. Copy them into the "
        "owner's account: journal context import --user-id <id>",
        old_dir, count, "" if count == 1 else "s",
    )
    return True


def compose_context_text(files: Iterable[tuple[str, str]]) -> str:
    """Join ``(name, content)`` pairs into the prompt's glossary block.

    Files are sorted by name; each is stripped and put under a heading made
    from its name ("_" and "-" become spaces). Empty files are left out; no
    files gives "".
    """
    parts: list[str] = []
    for name, content in sorted(files):
        body = content.strip()
        if not body:
            continue
        heading = name.replace("_", " ").replace("-", " ").strip()
        parts.append(f"# {heading}\n\n{body}")
    return "\n\n".join(parts)


class UserContextService:
    """The composed context text for one account, for OCR and transcription.

    ``transcription_enabled`` reads the ``transcription_context_enabled``
    runtime setting at call time, so switching it in Settings applies to the
    next voice note.
    """

    def __init__(
        self,
        repo: SQLiteContextFileRepository,
        *,
        transcription_enabled: Callable[[], bool] = lambda: True,
    ) -> None:
        self._repo = repo
        self._transcription_enabled = transcription_enabled

    def text_for(self, user_id: int) -> str:
        """The account's composed context files ("" when it has none)."""
        return compose_context_text(
            (f.name, f.content) for f in self._repo.list_files(user_id)
        )

    def ocr_context(self, user_id: int) -> str:
        return self.text_for(user_id)

    def transcription_context(self, user_id: int) -> str:
        if not self._transcription_enabled():
            return ""
        return self.text_for(user_id)
