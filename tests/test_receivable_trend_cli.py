"""`report receivable-trend` from the command line: the months, the file and the quiet month."""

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
    for suffix, issued, cents in (
        ("1", "2026-01-10", 4000),
        ("2", "2026-02-10", 6000),
    ):
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
            """,
            (
                f"inv-rtc-{suffix}",
                f"INV-RTC{suffix}",
                CLIENT,
                issued,
                issued,
                issued,
                issued,
                cents,
                cents,
                NOW,
                NOW,
            ),
        )
    return str(database.path)


def test_the_report_prints_the_months(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "receivable-trend", "--at", "2026-03-31", "--days", "3"]
    )
    assert result.exit_code == 0, result.output
    assert "2026-02" in result.output
    assert "10000" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "receivable.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "receivable-trend",
            "--at",
            "2026-03-31",
            "--days",
            "2",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,invoices,overdue")


def test_a_month_with_nothing_owed_reads_as_a_zero_row(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "receivable-trend", "--at", "2025-12-31", "--days", "1"]
    )
    assert result.exit_code == 0, result.output
    assert "cents owed 0" in result.output
