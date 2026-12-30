"""`report credit-pace` from the command line: the row, the file and the empty window."""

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
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-cpc-1', 'INV-CPC1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-10',
                  '2026-04-09', 9000, 0, 0, 9000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    for suffix, cents, on in (
        ("a", 2000, "2025-03-20"),
        ("b", 3000, "2026-03-20"),
    ):
        database.execute(
            """
            INSERT INTO credit_notes (
                id, number, invoice_id, reason, amount_cents, issued_on, created_at
            ) VALUES (?, ?, 'inv-cpc-1', 'rework', ?, ?, ?)
            """,
            (f"crn-cpc-{suffix}", f"CN-CPC{suffix}", cents, on, NOW),
        )
    return str(database.path)


def test_the_report_prints_the_change(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "credit-pace", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "5000" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "credit.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "credit-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,prior_month,notes")


def test_a_window_without_credit_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "credit-pace", "--from", "2026-11-01", "--to", "2026-11-30"],
    )
    assert result.exit_code == 0, result.output
    assert "nothing was credited" in result.output
