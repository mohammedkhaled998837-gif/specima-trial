"""`report credit-cover` from the command line: the row, the file and the empty day."""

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
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method,
                              status, created_at)
        VALUES ('pay-ccc-1', 'CC-C1', ?, '2026-02-01', 12000, 'bank_transfer', 'received', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-ccc-1', 'INV-CCC1', ?, '2026-01-01', '2026-01-31', 'issued', '2026-01-15',
                  '2026-03-22', 24000, 0, 0, 24000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    return str(database.path)


def test_the_report_prints_the_cover(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "credit-cover", "--at", "2026-03-14"]
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "45" in result.output


def test_the_window_can_be_shortened(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "credit-cover", "--at", "2026-03-14", "--days", "30"]
    )
    assert result.exit_code == 0, result.output
    assert "12000" in result.output


def test_the_report_writes_the_clients_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "cover.csv"
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "credit-cover", "--at", "2026-03-14", "--out", str(target)],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,credit_cents")


def test_a_day_without_credit_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "credit-cover", "--at", "2026-01-05"]
    )
    assert result.exit_code == 0, result.output
    assert "no client is holding credit" in result.output


def test_a_window_of_no_days_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "credit-cover", "--at", "2026-03-14", "--days", "0"]
    )
    assert result.exit_code == 2, result.output
