"""Schema migrations: ordering, contiguity, idempotence and drift detection."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock
from specima.errors import MigrationError, StorageError
from specima.store.db import Database
from specima.store.migrations import (
    applied_versions,
    apply_migrations,
    load_migrations,
    pending_migrations,
    split_statements,
)

CLOCK = FixedClock(datetime(2026, 3, 14, 7, 40, tzinfo=timezone.utc))
CORE_TABLES = {
    "analytes",
    "instruments",
    "methods",
    "method_analytes",
    "panels",
    "panel_items",
    "clients",
    "sites",
    "permit_limits",
    "price_lists",
    "price_list_items",
    "samples",
    "containers",
    "custody_events",
    "sample_tests",
    "runs",
    "run_tests",
    "qc_materials",
    "control_limits",
    "qc_results",
    "results",
    "invoices",
    "invoice_lines",
    "payments",
    "payment_allocations",
    "credit_notes",
    "audit_entries",
}


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    yield handle
    handle.close()


def test_shipped_migrations_are_numbered_from_one() -> None:
    migrations = load_migrations()
    assert [migration.version for migration in migrations] == list(range(1, len(migrations) + 1))
    assert migrations[0].filename == "0001_catalog.sql"
    assert len(migrations) >= 5


def test_apply_creates_every_table_and_records_the_versions(database: Database) -> None:
    applied = apply_migrations(database)
    assert len(applied) == len(load_migrations())
    assert applied_versions(database) == [migration.version for migration in applied]
    for table in CORE_TABLES:
        assert database.table_exists(table), table
    row = database.query_one("SELECT name, applied_at FROM schema_version WHERE version = 1")
    assert row is not None
    assert row["name"] == "catalog"
    assert row["applied_at"] == "2026-03-14T07:40:00Z"


def test_applying_twice_is_a_no_op(database: Database) -> None:
    apply_migrations(database)
    assert pending_migrations(database) == []
    assert apply_migrations(database) == []


def test_foreign_keys_are_enforced(database: Database) -> None:
    apply_migrations(database)
    with pytest.raises(StorageError):
        database.execute(
            """
            INSERT INTO samples (
                id, code, client_id, matrix, collected_at, status, created_at, updated_at
            ) VALUES ('smp_1', 'S-1', 'clt_missing', 'soil', 'x', 'registered', 'x', 'x')
            """
        )


def test_check_constraints_reject_impossible_records(database: Database) -> None:
    apply_migrations(database)
    database.execute(
        """
        INSERT INTO clients (id, code, name, tax_rate_bp, created_at, updated_at)
        VALUES ('clt_1', 'C-1', 'Northline Water', 0, 'x', 'x')
        """
    )
    with pytest.raises(StorageError):
        database.execute(
            """
            INSERT INTO samples (
                id, code, client_id, matrix, collected_at, status, created_at, updated_at
            ) VALUES ('smp_1', 'S-1', 'clt_1', 'not_a_matrix', 'x', 'registered', 'x', 'x')
            """
        )


def test_a_database_from_a_newer_release_is_refused(database: Database) -> None:
    apply_migrations(database)
    database.execute(
        "INSERT INTO schema_version (version, name, applied_at) VALUES (?, ?, ?)",
        (99, "from_the_future", "2026-03-14T07:40:00Z"),
    )
    with pytest.raises(MigrationError) as caught:
        pending_migrations(database)
    assert caught.value.context["versions"] == [99]


def test_a_broken_migration_leaves_no_half_applied_schema(database: Database) -> None:
    apply_migrations(database)
    database.execute(
        "INSERT INTO schema_version (version, name, applied_at) VALUES (?, ?, ?)",
        (99, "broken", "2026-03-14T07:40:00Z"),
    )
    with pytest.raises(MigrationError):
        apply_migrations(database)
    assert not database.table_exists("from_the_future")


def test_statement_splitter_keeps_literals_and_drops_comments() -> None:
    sql = """
    -- a comment with a ; semicolon
    CREATE TABLE a (name TEXT);
    INSERT INTO a (name) VALUES ('one;two');
    """
    statements = split_statements(sql)
    assert len(statements) == 2
    assert "'one;two'" in statements[1]
    assert split_statements("") == []
