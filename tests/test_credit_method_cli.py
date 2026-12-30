"""`report credit-method` from the command line: the methods, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-cmc', 'INV-CMC', ?, '2026-03-01', '2026-03-31', 'issued', '2026-04-01',
                  '2026-05-01', 2500, 0, 0, 2500, 0, ?, ?)
        """,
        (CLIENT, "2026-04-01T00:00:00Z", "2026-04-01T00:00:00Z"),
    )
    database.execute(
        """
        INSERT INTO credit_notes (id, number, invoice_id, reason, amount_cents, issued_on,
                                  created_at)
        VALUES ('cn-cmc', 'CN-CMC', 'inv-cmc', 'goodwill', 900, '2026-04-10',
                '2026-04-10T00:00:00Z')
        """
    )
    return str(database.path)


def test_the_report_prints_the_unattributed_row(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "credit-method", "--from", "2026-04-01", "--to", "2026-04-30"],
    )
    assert result.exit_code == 0, result.output
    assert "(no line)" in result.output


def test_the_report_writes_the_methods_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "credited.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "credit-method",
            "--from",
            "2026-04-01",
            "--to",
            "2026-04-30",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("method,name,credits")


def test_a_window_with_no_credit_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "credit-method", "--from", "2026-11-01", "--to", "2026-11-30"],
    )
    assert result.exit_code == 0, result.output
    assert "no credit note was issued in this window" in result.output
