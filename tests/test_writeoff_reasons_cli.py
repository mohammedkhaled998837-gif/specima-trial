"""`report writeoff-reasons` from the command line: the reasons, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    invoice = new_id("inv", clock=database.clock, random_source=lambda _: b"r" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-WR1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-10', '2026-03-12',
                  7000, 0, 0, 7000, 0, ?, ?)
        """,
        (invoice, CLIENT, NOW, NOW),
    )
    BillingRepository(database).write_off(
        actor="nour", invoice_id=invoice, reason="client closed", issued_on="2026-02-20"
    )
    return str(database.path)


def test_the_report_prints_the_reason(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "writeoff-reasons",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "client closed" in result.output
    assert "7000" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "reasons.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "writeoff-reasons",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,reason,writeoffs")


def test_a_window_without_writeoffs_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "writeoff-reasons",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "nothing was written off" in result.output
