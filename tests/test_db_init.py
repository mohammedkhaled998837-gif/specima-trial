"""Initialising a database is safe to do twice.

`specima db init` is the first command anyone runs, and it is run again after every
upgrade: it applies whatever migrations are missing and reports the version. Running it
on a database that already has data must add nothing, change nothing and lose nothing.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock
from specima.store.db import Database
from specima.store.migrations import apply_migrations

CLOCK = FixedClock(datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc))


def _run(runner: CliRunner, db_path: Path, *args: str):  # type: ignore[no-untyped-def]
    return runner.invoke(main, ["--db", str(db_path), *args])


def test_initialising_twice_keeps_the_rows_and_the_version(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    assert (
        _run(runner, db_path, "client", "add", "--code", "NW-1", "--name", "Northline").exit_code
        == 0
    )
    again = _run(runner, db_path, "--json", "db", "init")
    assert again.exit_code == 0, again.output
    database = Database(db_path, CLOCK).open()
    try:
        assert database.scalar("SELECT count(*) FROM clients") == 1
        assert int(str(database.scalar("SELECT count(*) FROM schema_version"))) > 0
    finally:
        database.close()


def test_a_fresh_file_is_created_at_the_current_version(tmp_path: Path) -> None:
    db_path = tmp_path / "fresh.db"
    assert _run(CliRunner(), db_path, "--json", "db", "init").exit_code == 0
    database = Database(db_path, CLOCK).open()
    try:
        applied = database.scalar("SELECT count(*) FROM schema_version")
    finally:
        database.close()
    reference = Database(tmp_path / "reference.db", CLOCK).open()
    try:
        apply_migrations(reference)
        expected = reference.scalar("SELECT count(*) FROM schema_version")
    finally:
        reference.close()
    assert applied == expected


def test_status_names_the_migrations_a_database_is_missing(tmp_path: Path) -> None:
    """An upgrade that has not been applied yet is visible before a command fails on it."""
    runner = CliRunner()
    db_path = tmp_path / "lab.db"
    assert _run(runner, db_path, "db", "init").exit_code == 0
    fresh = _run(runner, db_path, "--json", "db", "status")
    assert fresh.exit_code == 0, fresh.output
    assert json.loads(fresh.stdout)["pending"] == []
    database = Database(db_path, CLOCK).open()
    try:
        newest = database.scalar("SELECT max(version) FROM schema_version")
        database.execute("DELETE FROM schema_version WHERE version = ?", (newest,))
    finally:
        database.close()
    behind = _run(runner, db_path, "--json", "db", "status")
    assert behind.exit_code == 0, behind.output
    pending = json.loads(behind.stdout)["pending"]
    assert len(pending) == 1
    assert pending[0].endswith(".sql")
    assert pending[0] in _run(runner, db_path, "db", "status").output
