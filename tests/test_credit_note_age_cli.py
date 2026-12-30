"""`report credit-note-age` from the command line: the accounts, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute("UPDATE clients SET code = 'CA-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-ca-1', 'INV-CA1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-01',
                  '2026-03-03', 10000, 0, 0, 10000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, reason, amount_cents, issued_on, created_at
        ) VALUES ('crn-ca-1', 'CR-CA1', 'inv-ca-1', 'retest', 500, '2026-02-11', ?)
        """,
        (NOW,),
    )
    return str(database.path)


def test_the_report_prints_the_wait(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "credit-note-age",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "CA-1" in result.output
    assert "10" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "age.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "credit-note-age",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,notes,mean_days")


def test_a_window_without_notes_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "credit-note-age",
            "--from",
            "2026-08-01",
            "--to",
            "2026-08-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no credit note was issued" in result.output
