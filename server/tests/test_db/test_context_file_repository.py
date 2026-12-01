"""Per-user context files (W8): storage, size caps and isolation."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest

from journal.db.context_file_repository import (
    MAX_ACCOUNT_BYTES,
    MAX_FILE_BYTES,
    MAX_FILES,
    ContextFileError,
    SQLiteContextFileRepository,
)
from journal.db.user_repository import SQLiteUserRepository

if TYPE_CHECKING:
    from journal.db.factory import ConnectionFactory


@pytest.fixture
def users(factory: ConnectionFactory) -> SQLiteUserRepository:
    return SQLiteUserRepository(factory)


@pytest.fixture
def files(factory: ConnectionFactory) -> SQLiteContextFileRepository:
    return SQLiteContextFileRepository(factory)


@pytest.fixture
def alice(users: SQLiteUserRepository) -> int:
    return users.create_user("alice@example.com", "Alice").id


@pytest.fixture
def bob(users: SQLiteUserRepository) -> int:
    return users.create_user("bob@example.com", "Bob").id


def test_a_new_user_has_no_files(files: SQLiteContextFileRepository, alice: int) -> None:
    assert files.list_files(alice) == []


def test_put_creates_then_replaces(files: SQLiteContextFileRepository, alice: int) -> None:
    created = files.put_file(alice, "people", "Ada\nBabbage")
    assert created.name == "people"
    assert created.content == "Ada\nBabbage"
    replaced = files.put_file(alice, "people", "Ada Lovelace")
    assert [f.content for f in files.list_files(alice)] == ["Ada Lovelace"]
    assert replaced.updated_at >= created.updated_at


def test_files_list_in_name_order(files: SQLiteContextFileRepository, alice: int) -> None:
    for name in ("places", "glossary", "people"):
        files.put_file(alice, name, name)
    assert [f.name for f in files.list_files(alice)] == ["glossary", "people", "places"]


def test_users_never_see_each_others_files(
    files: SQLiteContextFileRepository, alice: int, bob: int,
) -> None:
    files.put_file(alice, "glossary", "Grasmere")
    files.put_file(bob, "glossary", "Seething Lane")
    assert [f.content for f in files.list_files(alice)] == ["Grasmere"]
    assert [f.content for f in files.list_files(bob)] == ["Seething Lane"]
    assert files.delete_file(bob, "glossary") is True
    assert [f.content for f in files.list_files(alice)] == ["Grasmere"]


def test_delete_reports_whether_a_file_was_there(
    files: SQLiteContextFileRepository, alice: int,
) -> None:
    files.put_file(alice, "people", "x")
    assert files.delete_file(alice, "people") is True
    assert files.delete_file(alice, "people") is False


@pytest.mark.parametrize(
    "name",
    ["", " people", "a/b", "../etc", "people.md", "x" * 49, "naïve", "-dash"],
)
def test_names_are_short_plain_words(
    files: SQLiteContextFileRepository, alice: int, name: str,
) -> None:
    with pytest.raises(ContextFileError) as exc:
        files.put_file(alice, name, "x")
    assert exc.value.code == "invalid_name"
    assert files.list_files(alice) == []


@pytest.mark.parametrize("name", ["people", "Places", "my_glossary", "work-2026", "x" * 48])
def test_names_that_are_allowed(
    files: SQLiteContextFileRepository, alice: int, name: str,
) -> None:
    assert files.put_file(alice, name, "x").name == name


def test_a_file_over_32_kb_is_refused(files: SQLiteContextFileRepository, alice: int) -> None:
    files.put_file(alice, "big", "a" * MAX_FILE_BYTES)  # exactly the cap is fine
    with pytest.raises(ContextFileError) as exc:
        files.put_file(alice, "big", "a" * (MAX_FILE_BYTES + 1))
    assert exc.value.code == "file_too_large"
    assert len(files.list_files(alice)[0].content) == MAX_FILE_BYTES


def test_size_counts_utf8_bytes_not_characters(
    files: SQLiteContextFileRepository, alice: int,
) -> None:
    # "é" is two bytes in UTF-8: half the cap in characters is the whole cap in bytes.
    files.put_file(alice, "accents", "é" * (MAX_FILE_BYTES // 2))
    with pytest.raises(ContextFileError):
        files.put_file(alice, "accents", "é" * (MAX_FILE_BYTES // 2 + 1))


def test_an_account_over_100_kb_is_refused(
    files: SQLiteContextFileRepository, alice: int, bob: int,
) -> None:
    for i in range(MAX_ACCOUNT_BYTES // MAX_FILE_BYTES):  # three full files
        files.put_file(alice, f"f{i}", "a" * MAX_FILE_BYTES)
    room = MAX_ACCOUNT_BYTES - 3 * MAX_FILE_BYTES
    files.put_file(alice, "last", "a" * room)
    with pytest.raises(ContextFileError) as exc:
        files.put_file(alice, "one-more", "a")
    assert exc.value.code == "account_full"
    # Replacing a file counts its new size, not old + new.
    files.put_file(alice, "last", "b" * room)
    # Bob's room is his own.
    files.put_file(bob, "f0", "a" * MAX_FILE_BYTES)


def test_files_go_when_the_user_goes(
    factory: ConnectionFactory, files: SQLiteContextFileRepository, alice: int,
) -> None:
    files.put_file(alice, "people", "x")
    conn = factory.get()
    conn.execute("DELETE FROM users WHERE id = ?", (alice,))
    conn.commit()
    assert files.list_files(alice) == []


def test_the_table_refuses_a_duplicate_name(factory: ConnectionFactory, alice: int) -> None:
    conn = factory.get()
    conn.execute(
        "INSERT INTO user_context_files (user_id, name, content) VALUES (?, 'p', 'x')",
        (alice,),
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO user_context_files (user_id, name, content) VALUES (?, 'p', 'y')",
            (alice,),
        )


def test_an_account_holds_at_most_50_files(
    files: SQLiteContextFileRepository, alice: int,
) -> None:
    for i in range(MAX_FILES):
        files.put_file(alice, f"f{i}", "")
    with pytest.raises(ContextFileError) as exc:
        files.put_file(alice, "one-more", "")
    assert exc.value.code == "too_many_files"
    files.put_file(alice, "f0", "replacing is fine")


def test_content_that_is_not_valid_unicode_is_refused(
    files: SQLiteContextFileRepository, alice: int,
) -> None:
    with pytest.raises(ContextFileError) as exc:
        files.put_file(alice, "people", "Ada \ud800")
    assert exc.value.code == "invalid_field"
    assert files.list_files(alice) == []
