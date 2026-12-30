"""`report rush-pace` from the command line: the row, the file and the empty window."""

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
    for suffix, issued, rush, base in (
        ("a", "2025-03-10", 1000, 4000),
        ("b", "2026-03-10", 2000, 4000),
    ):
        invoice = f"inv-rpc-{suffix}"
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
            """,
            (
                invoice,
                f"INV-RPC{suffix}",
                CLIENT,
                issued,
                issued,
                issued,
                issued,
                base + rush,
                base + rush,
                NOW,
                NOW,
            ),
        )
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, sample_test_id, quantity,
                unit_price_cents, amount_cents
            ) VALUES (?, ?, 1, 'test', 'Nitrate', NULL, 1, ?, ?)
            """,
            (f"inl-rpc-{suffix}-a", invoice, base, base),
        )
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, sample_test_id, quantity,
                unit_price_cents, amount_cents
            ) VALUES (?, ?, 2, 'rush', 'Rush', NULL, 1, ?, ?)
            """,
            (f"inl-rpc-{suffix}-b", invoice, rush, rush),
        )
    return str(database.path)


def test_the_report_prints_the_premium(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "rush-pace", "--from", "2026-03-01", "--to", "2026-03-31"]
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "10000" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "rush.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "rush-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,prior_month,rush_cents")


def test_a_window_without_rush_work_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "rush-pace", "--from", "2026-09-01", "--to", "2026-09-30"]
    )
    assert result.exit_code == 0, result.output
    assert "no rush work was billed" in result.output
