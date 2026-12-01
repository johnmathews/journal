"""Per-user context files: the markdown lists that prime OCR and transcription.

Each account keeps its own files (``user_context_files``, migration 0040). A
file has a short plain name ("people", "places", "glossary") and markdown
content. Caps keep the prompts and the table bounded: 32 KB a file and 100 KB
an account, counted in UTF-8 bytes, and 50 files an account. A write that
would break any of them is refused whole.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import sqlite3

    from journal.db.factory import ConnectionFactory

MAX_FILE_BYTES = 32 * 1024
MAX_ACCOUNT_BYTES = 100 * 1024
MAX_FILES = 50

# A letter or digit, then up to 47 letters, digits, spaces, "_" or "-".
# ASCII only, no dots or slashes: the name sits in a URL and a prompt heading.
_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,47}")


class ContextFileError(ValueError):
    """A context file write the rules refuse. ``code`` is the API error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ContextFile:
    name: str
    content: str
    updated_at: str


def validate_name(name: str) -> None:
    """Raise ``ContextFileError("invalid_name")`` unless ``name`` is allowed."""
    if not _NAME_RE.fullmatch(name) or name != name.strip():
        raise ContextFileError(
            "invalid_name",
            "A file name is 1 to 48 letters, digits, spaces, '_' or '-', "
            "starting with a letter or digit.",
        )


def _size(content: str) -> int:
    try:
        return len(content.encode("utf-8"))
    except UnicodeEncodeError:
        # JSON allows a lone surrogate ("\ud800"); UTF-8 and SQLite do not.
        raise ContextFileError(
            "invalid_field", "content must be valid Unicode text"
        ) from None


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class SQLiteContextFileRepository:
    """Context files, always scoped to one user id."""

    def __init__(self, factory: ConnectionFactory) -> None:
        self._factory = factory

    def _conn(self) -> sqlite3.Connection:
        return self._factory.get()

    def list_files(self, user_id: int) -> list[ContextFile]:
        rows = self._conn().execute(
            "SELECT name, content, updated_at FROM user_context_files "
            "WHERE user_id = ? ORDER BY name",
            (user_id,),
        ).fetchall()
        return [ContextFile(r["name"], r["content"], r["updated_at"]) for r in rows]

    def put_file(self, user_id: int, name: str, content: str) -> ContextFile:
        """Create or replace one file, inside both size caps."""
        validate_name(name)
        size = _size(content)
        if size > MAX_FILE_BYTES:
            raise ContextFileError(
                "file_too_large",
                f"A context file can be at most {MAX_FILE_BYTES // 1024} KB.",
            )
        conn = self._conn()
        # IMMEDIATE takes the write lock before the size check, so two
        # concurrent writes cannot both fit under the account cap.
        conn.execute("BEGIN IMMEDIATE")
        try:
            others = conn.execute(
                "SELECT content FROM user_context_files WHERE user_id = ? AND name != ?",
                (user_id, name),
            ).fetchall()
            if len(others) >= MAX_FILES:
                raise ContextFileError(
                    "too_many_files",
                    f"An account can have at most {MAX_FILES} context files.",
                )
            if sum(_size(r["content"]) for r in others) + size > MAX_ACCOUNT_BYTES:
                raise ContextFileError(
                    "account_full",
                    f"An account's context files can total at most "
                    f"{MAX_ACCOUNT_BYTES // 1024} KB.",
                )
            now = _now_iso()
            conn.execute(
                "INSERT INTO user_context_files (user_id, name, content, updated_at) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT (user_id, name) DO UPDATE SET "
                "content = excluded.content, updated_at = excluded.updated_at",
                (user_id, name, content, now),
            )
        except BaseException:
            conn.rollback()
            raise
        conn.commit()
        return ContextFile(name=name, content=content, updated_at=now)

    def any_files(self) -> bool:
        """Whether any account has a context file (used by a startup check)."""
        row = self._conn().execute("SELECT 1 FROM user_context_files LIMIT 1").fetchone()
        return row is not None

    def delete_file(self, user_id: int, name: str) -> bool:
        conn = self._conn()
        cursor = conn.execute(
            "DELETE FROM user_context_files WHERE user_id = ? AND name = ?",
            (user_id, name),
        )
        conn.commit()
        return cursor.rowcount > 0
