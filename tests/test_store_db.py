"""The database handle: pragmas, permissions, transactions and savepoints."""

from __future__ import annotations

import os
import sqlite3
import stat
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock
from specima.errors import StorageError
from specima.store.db import Database

CLOCK = FixedClock(datetime(2026, 3, 14, 9, 30, tzinfo=timezone.utc))


def clerk_changes_their_mind(database: Database) -> None:
    """A write that raises inside its transaction must leave nothing behind."""
    with database.transaction():
        database.execute("INSERT INTO widget (name) VALUES (?)", ("first",))
        raise RuntimeError("counter clerk changed their mind")


def inner_fails(database: Database) -> None:
    """A failure inside a nested block must not undo the outer block."""
    with database.transaction():
        database.execute("INSERT INTO widget (name) VALUES (?)", ("inner",))
        raise ValueError("inner problem")


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "laboratory.db"


@pytest.fixture
def database(db_path: Path) -> Iterator[Database]:
    database = Database(db_path, CLOCK).open()
    database.execute("CREATE TABLE widget (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
    yield database
    database.close()


def test_open_creates_a_private_file_with_wal_and_foreign_keys(db_path: Path) -> None:
    with Database(db_path, CLOCK) as database:
        if os.name != "nt":  # Windows has no owner-only mode bits
            assert stat.S_IMODE(db_path.stat().st_mode) == 0o600
        assert database.scalar("PRAGMA journal_mode") == "wal"
        assert database.scalar("PRAGMA foreign_keys") == 1


def test_open_refuses_a_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        Database(tmp_path / "missing" / "laboratory.db", CLOCK).open()


def test_using_a_closed_database_is_a_storage_error(db_path: Path) -> None:
    database = Database(db_path, CLOCK).open()
    database.close()
    with pytest.raises(StorageError):
        database.query_all("SELECT 1")


def test_transaction_commits_on_success(database: Database) -> None:
    with database.transaction():
        database.execute("INSERT INTO widget (name) VALUES (?)", ("first",))
    assert database.scalar("SELECT count(*) FROM widget") == 1


def test_transaction_rolls_back_on_error(database: Database) -> None:
    with pytest.raises(RuntimeError), database.transaction():
        database.execute("INSERT INTO widget (name) VALUES (?)", ("first",))
        raise RuntimeError("counter clerk changed their mind")
    assert database.scalar("SELECT count(*) FROM widget") == 0


def test_nested_transaction_joins_the_outer_one(database: Database) -> None:
    with database.transaction():
        database.execute("INSERT INTO widget (name) VALUES (?)", ("outer",))
        with database.transaction():
            database.execute("INSERT INTO widget (name) VALUES (?)", ("inner",))
    assert database.scalar("SELECT count(*) FROM widget") == 2


def test_nested_failure_only_undoes_the_inner_block(database: Database) -> None:
    with database.transaction():
        database.execute("INSERT INTO widget (name) VALUES (?)", ("outer",))
        with pytest.raises(ValueError), database.transaction():
            database.execute("INSERT INTO widget (name) VALUES (?)", ("inner",))
            raise ValueError("inner problem")
        database.execute("INSERT INTO widget (name) VALUES (?)", ("later",))
    names = [row["name"] for row in database.query_all("SELECT name FROM widget ORDER BY id")]
    assert names == ["outer", "later"]


def assert_in_transaction(database: Database, expected: bool) -> None:
    assert database.in_transaction is expected


def open_a_nested_transaction(database: Database) -> None:
    with database.transaction():
        assert database.in_transaction


def test_depth_is_tracked(database: Database) -> None:
    assert_in_transaction(database, False)
    with database.transaction():
        assert database.in_transaction
        open_a_nested_transaction(database)
    assert_in_transaction(database, False)


def test_integrity_errors_become_storage_errors(database: Database) -> None:
    database.execute(
        "CREATE TABLE strict_table (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE)"
    )
    database.execute("INSERT INTO strict_table (name) VALUES (?)", ("once",))
    with pytest.raises(StorageError):
        database.execute("INSERT INTO strict_table (name) VALUES (?)", ("once",))


def test_query_helpers_shape_results(database: Database) -> None:
    database.execute("INSERT INTO widget (name) VALUES (?)", ("only",))
    row = database.query_one("SELECT name FROM widget")
    assert row is not None
    assert row["name"] == "only"
    assert database.query_one("SELECT name FROM widget WHERE name = ?", ("absent",)) is None
    assert [r["name"] for r in database.query_all("SELECT name FROM widget")] == ["only"]
    assert database.scalar("SELECT count(*) FROM widget") == 1
    assert database.scalar("SELECT count(*) FROM widget WHERE name = ?", ("absent",)) == 0


def test_table_exists(database: Database) -> None:
    assert database.table_exists("widget")
    assert not database.table_exists("gadget")


def test_insert_returns_the_row_id(database: Database) -> None:
    first = database.insert("INSERT INTO widget (name) VALUES (?)", ("a",))
    second = database.insert("INSERT INTO widget (name) VALUES (?)", ("b",))
    assert (first, second) == (1, 2)


def test_reopening_the_same_file_keeps_the_data(db_path: Path) -> None:
    with Database(db_path, CLOCK) as database:
        database.execute("CREATE TABLE widget (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        with database.transaction():
            database.execute("INSERT INTO widget (name) VALUES (?)", ("kept",))
    with Database(db_path, CLOCK) as database:
        assert database.scalar("SELECT name FROM widget") == "kept"


def test_bad_sql_is_a_storage_error(database: Database) -> None:
    with pytest.raises(StorageError):
        database.query_all("SELECT * FROM no_such_table")


def use_closed_connection(connection: sqlite3.Connection) -> None:
    connection.execute("SELECT 1")


def test_connection_is_reused_and_closed(db_path: Path) -> None:
    database = Database(db_path, CLOCK).open()
    connection = database.connection
    assert database.open().connection is connection
    database.close()
    with pytest.raises(sqlite3.ProgrammingError):
        use_closed_connection(connection)
