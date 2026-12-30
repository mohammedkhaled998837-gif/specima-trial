"""One command, one transaction: the defect the model named, and the fix.

`command_scope` used to default to no transaction, so a command that wrote
several rows ran in autocommit and a failure half-way left the database with the
first half of an invoice. These tests fail against that default and pass once the
transaction is what a command gets unless it says otherwise.
"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from billing_setup import seed_release
from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.audit import AuditLog
from specima.store.db import Database

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
SAMPLE = new_id("smp", clock=CLOCK, random_source=lambda n: b"\x02" * n)
METHOD = new_id("mth", clock=CLOCK, random_source=lambda n: b"\x03" * n)
ANALYTE = new_id("ana", clock=CLOCK, random_source=lambda n: b"\x04" * n)
METHOD_ANALYTE = new_id("mta", clock=CLOCK, random_source=lambda n: b"\x05" * n)
TEST = new_id("tst", clock=CLOCK, random_source=lambda n: b"\x06" * n)


def _seed(database: Database) -> None:
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline Water', 500, 30, ?, ?)
        """,
        (CLIENT, now, now),
    )
    database.execute(
        "INSERT INTO analytes (id, code, name, default_unit, created_at)"
        " VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)",
        (ANALYTE, now),
    )
    database.execute(
        "INSERT INTO methods (id, code, name, technique, created_at)"
        " VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)",
        (METHOD, now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (METHOD_ANALYTE, METHOD, ANALYTE, now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (SAMPLE, CLIENT, now, now),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (TEST, SAMPLE, METHOD_ANALYTE),
    )
    seed_release(database, TEST)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "lab.db"
    runner = CliRunner()
    assert runner.invoke(main, ["--db", str(path), "db", "init"]).exit_code == 0
    database = Database(path, CLOCK).open()
    _seed(database)
    database.close()
    return path


def test_a_write_command_opens_a_transaction(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The default is the transaction: a command that writes cannot forget it."""
    opened: list[str] = []
    original = Database.transaction

    def spy(self: Database) -> object:
        opened.append(str(self.path))
        return original(self)

    monkeypatch.setattr(Database, "transaction", spy)
    runner = CliRunner()
    built = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "--json",
            "invoice",
            "build",
            "--client",
            "NW-1",
            "--period",
            "2026-03-01..2026-03-31",
            "--issue-date",
            "2026-03-31",
        ],
    )
    assert built.exit_code == 0, built.output
    assert opened, "the command wrote without opening a transaction"


def test_a_failure_after_the_first_write_leaves_nothing(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An invoice and its lines are one unit: a failure on the way leaves no invoice."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the audit log is unavailable")

    monkeypatch.setattr(AuditLog, "record", refuse)
    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "invoice",
            "build",
            "--client",
            "NW-1",
            "--period",
            "2026-03-01..2026-03-31",
            "--issue-date",
            "2026-03-31",
        ],
    )
    assert result.exit_code != 0
    database = Database(db_path, CLOCK).open()
    try:
        invoices = database.query_one("SELECT count(*) AS count FROM invoices")
        lines = database.query_one("SELECT count(*) AS count FROM invoice_lines")
    finally:
        database.close()
    assert invoices is not None
    assert int(invoices["count"]) == 0, "the invoice survived the failure"
    assert lines is not None
    assert int(lines["count"]) == 0, "the lines survived the failure"


def test_every_command_declares_whether_it_writes() -> None:
    """`command_scope()` must be called with an explicit `write=`.

    The defect was a default nobody looked at: fifty commands inherited "no
    transaction" and nine of them wrote. Requiring the argument turns that
    silence into a decision a reviewer can see on the line.
    """
    silent: list[str] = []  # every decorator that opens the database, at any level
    for path in sorted(Path("src/specima/cli").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = ast.unparse(node.func)
            if name not in {"command_scope", "with_database"}:
                continue
            keywords = {keyword.arg for keyword in node.keywords}
            if "write" not in keywords:
                silent.append(f"{path.name}:{node.lineno}")
    assert not silent, "commands that do not say whether they write: " + ", ".join(silent)
