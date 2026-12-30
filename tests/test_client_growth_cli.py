"""`report client-growth` from the command line: the quarters, the file and the empty window."""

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
    database.execute("UPDATE clients SET code = 'CG-1' WHERE id = ?", (CLIENT,))
    for suffix, total, issued in (("1", 40000, "2026-01-10"), ("2", 30000, "2026-04-10")):
        database.execute(
            """
            INSERT INTO invoices (
                id, number, client_id, period_start, period_end, status, issue_date, due_date,
                net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'issued', ?, ?, ?, 0, 0, ?, 0, ?, ?)
            """,
            (
                f"inv-cg-{suffix}",
                f"INV-CG{suffix}",
                CLIENT,
                issued,
                issued,
                issued,
                issued,
                total,
                total,
                NOW,
                NOW,
            ),
        )
    return str(database.path)


def test_the_report_prints_both_quarters(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "client-growth", "--from", "2026-01-01", "--to", "2026-06-30"],
    )
    assert result.exit_code == 0, result.output
    assert "2026-Q1" in result.output
    assert "2026-Q2" in result.output
    assert "-2500" in result.output


def test_the_report_writes_the_quarters_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "growth.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-growth",
            "--from",
            "2026-01-01",
            "--to",
            "2026-06-30",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,quarter,invoiced_cents")


def test_a_window_without_invoices_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "client-growth", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no invoice was issued" in result.output
