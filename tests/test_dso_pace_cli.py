"""`report dso-pace` from the command line: the row, the file and the empty window."""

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
    for suffix, issued, paid_on in (
        ("a", "2025-03-01", "2025-03-21"),
        ("b", "2026-03-01", "2026-03-11"),
    ):
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'paid', ?, ?, 5000, 0, 0, 5000, 5000, ?, ?)
            """,
            (
                f"inv-dpc-{suffix}",
                f"INV-DPC{suffix}",
                CLIENT,
                issued,
                issued,
                issued,
                paid_on,
                NOW,
                NOW,
            ),
        )
        database.execute(
            """
            INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method,
                                  status, created_at)
            VALUES (?, ?, ?, ?, 5000, 'bank_transfer', 'allocated', ?)
            """,
            (f"pay-dpc-{suffix}", f"DPC-{suffix}", CLIENT, paid_on, NOW),
        )
        database.execute(
            """
            INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
            VALUES (?, ?, ?, 5000, ?)
            """,
            (f"alc-dpc-{suffix}", f"pay-dpc-{suffix}", f"inv-dpc-{suffix}", paid_on + "T00:00:00Z"),
        )
    return str(database.path)


def test_the_report_prints_the_change(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "dso-pace", "--from", "2026-03-01", "--to", "2026-03-31"]
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "-10" in result.output


def test_the_report_writes_the_accounts_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "pace.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "dso-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,settled")


def test_a_window_without_settlements_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "dso-pace", "--from", "2026-09-01", "--to", "2026-09-30"]
    )
    assert result.exit_code == 0, result.output
    assert "nothing settled" in result.output
