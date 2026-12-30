"""A backup never overwrites, and never lands where it cannot be written.

Both refusals exist in `Database.backup_to`; these tests are what keeps them. A backup
that silently replaced a file would destroy the only copy of yesterday's state, and
that is the one thing a backup must not do.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock
from specima.errors import StorageError
from specima.store.db import Database
from specima.store.migrations import apply_migrations

CLOCK = FixedClock(datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc))


def test_a_backup_refuses_to_overwrite_an_existing_file(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db", CLOCK).open()
    try:
        existing = tmp_path / "yesterday.db"
        existing.write_bytes(b"the only copy")
        with pytest.raises(StorageError, match="refusing to overwrite"):
            database.backup_to(existing)
        assert existing.read_bytes() == b"the only copy"
    finally:
        database.close()


def test_a_backup_into_a_directory_that_is_not_there_is_refused(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db", CLOCK).open()
    try:
        with pytest.raises(StorageError, match="directory does not exist"):
            database.backup_to(tmp_path / "missing" / "copy.db")
    finally:
        database.close()


def test_a_backup_is_a_database_that_opens_and_verifies(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db", CLOCK).open()
    try:
        target = tmp_path / "copy.db"
        written = database.backup_to(target)
        assert written == target
        copy = Database(target, CLOCK).open()
        try:
            assert copy.integrity_check() == "ok"
        finally:
            copy.close()
    finally:
        database.close()


def _seeded(tmp_path: Path, codes: tuple[str, ...]) -> Database:
    """A migrated database holding one client per code."""
    database = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(database)
    for index, code in enumerate(codes):
        database.execute(
            "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (f"clt_restore_{index}", code, code, database.now_text(), database.now_text()),
        )
    return database


def _codes(database: Database) -> list[str]:
    return [
        str(row["code"]) for row in database.query_all("SELECT code FROM clients ORDER BY code")
    ]


def test_a_restore_replaces_the_data_with_the_backup(tmp_path: Path) -> None:
    live = _seeded(tmp_path, ("NW-1",))
    backup = tmp_path / "backup.db"
    live.backup_to(backup)
    live.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        ("clt_later", "SV-1", "Silver", live.now_text(), live.now_text()),
    )
    assert _codes(live) == ["NW-1", "SV-1"]
    try:
        live.restore_from(backup, allow_data=True)
        assert _codes(live) == ["NW-1"]
    finally:
        live.close()


def test_a_restore_leaves_the_backup_file_alone(tmp_path: Path) -> None:
    """The direction of a restore is the one thing that cannot be got wrong."""
    live = _seeded(tmp_path, ("NW-1",))
    backup = tmp_path / "backup.db"
    live.backup_to(backup)
    before = backup.read_bytes()
    live.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        ("clt_later", "SV-1", "Silver", live.now_text(), live.now_text()),
    )
    try:
        live.restore_from(backup, allow_data=True)
        assert backup.read_bytes() == before
        assert _codes(live) == ["NW-1"]
    finally:
        live.close()


def test_a_restore_refuses_a_database_that_holds_data(tmp_path: Path) -> None:
    live = _seeded(tmp_path, ("NW-1",))
    backup = tmp_path / "backup.db"
    live.backup_to(backup)
    try:
        with pytest.raises(StorageError, match="already holds data"):
            live.restore_from(backup)
        assert _codes(live) == ["NW-1"]
    finally:
        live.close()


def test_a_restore_keeps_the_database_it_replaced(tmp_path: Path) -> None:
    live = _seeded(tmp_path, ("NW-1",))
    backup = tmp_path / "backup.db"
    live.backup_to(backup)
    live.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        ("clt_later", "SV-1", "Silver", live.now_text(), live.now_text()),
    )
    try:
        safety = live.restore_from(backup, allow_data=True)
        assert safety == Path(f"{tmp_path / 'lab.db'}.before-restore")
        kept = Database(safety, CLOCK).open()
        try:
            assert _codes(kept) == ["NW-1", "SV-1"]
        finally:
            kept.close()
    finally:
        live.close()


def test_a_restore_into_an_empty_database_needs_no_force(tmp_path: Path) -> None:
    live = _seeded(tmp_path, ("NW-1",))
    backup = tmp_path / "backup.db"
    live.backup_to(backup)
    live.close()
    empty = Database(tmp_path / "fresh.db", CLOCK).open()
    try:
        empty.restore_from(backup)
        assert _codes(empty) == ["NW-1"]
    finally:
        empty.close()


def test_a_restore_refuses_a_file_that_is_not_a_database(tmp_path: Path) -> None:
    live = _seeded(tmp_path, ("NW-1",))
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database")
    try:
        with pytest.raises(StorageError):
            live.restore_from(junk)
    finally:
        live.close()


def test_a_restore_refuses_a_missing_file(tmp_path: Path) -> None:
    live = _seeded(tmp_path, ("NW-1",))
    try:
        with pytest.raises(StorageError, match="no such backup"):
            live.restore_from(tmp_path / "gone.db")
    finally:
        live.close()


def test_a_restore_refuses_the_database_itself(tmp_path: Path) -> None:
    live = _seeded(tmp_path, ("NW-1",))
    try:
        with pytest.raises(StorageError, match="same file"):
            live.restore_from(tmp_path / "lab.db")
    finally:
        live.close()


def test_a_restore_checks_the_database_it_just_wrote(tmp_path: Path) -> None:
    """The source passed its check; the copy is what the next command will read."""
    live = _seeded(tmp_path, ("NW-1",))
    backup = tmp_path / "backup.db"
    live.backup_to(backup)
    try:
        live.restore_from(backup, allow_data=True)
        assert live.integrity_check() == "ok"
        assert _codes(live) == ["NW-1"]
    finally:
        live.close()
