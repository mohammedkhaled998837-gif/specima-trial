"""`report rush-revenue` from the command line: the months, the file and the empty window."""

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
    database.execute("UPDATE clients SET code = 'RR-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-rr-1', 'INV-RR1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-10',
                  '2026-03-12', 10000, 0, 0, 10000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    for position, kind, amount in ((1, "test", 8000), (2, "rush", 2000)):
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, quantity, unit_price_cents,
                amount_cents
            ) VALUES (?, 'inv-rr-1', ?, ?, 'Nitrate', 1, ?, ?)
            """,
            (f"inl-rr-{position}", position, kind, amount, amount),
        )
    return str(database.path)


def test_the_report_prints_the_premium(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "rush-revenue", "--from", "2026-02-01", "--to", "2026-02-28"],
    )
    assert result.exit_code == 0, result.output
    assert "RR-1" in result.output
    assert "2000" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "rush.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "rush-revenue",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,month,base_cents")


def test_a_window_without_invoices_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "rush-revenue", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no invoice was issued" in result.output
