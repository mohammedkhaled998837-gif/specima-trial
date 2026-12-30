"""`report invoice-size` from the command line: the bands, the file, and the empty window.

The store test proves the arithmetic; these prove the office can read it - on screen, into a file it
can send, and as a plain sentence when the window holds no invoices.
"""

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
        ) VALUES ('inv-size-1', 'INV-S1', ?, '2026-10-01', '2026-10-31', 'issued', '2026-10-05',
                  '2026-11-04', 300000, 0, 0, 300000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    return str(database.path)


def test_the_report_prints_a_band(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "invoice-size", "--from", "2026-10-01", "--to", "2026-10-31"],
    )
    assert result.exit_code == 0, result.output
    assert "1k-5k" in result.output


def test_the_report_writes_the_bands_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "sizes.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "invoice-size",
            "--from",
            "2026-10-01",
            "--to",
            "2026-10-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,bucket,invoices")


def test_a_window_without_invoices_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "invoice-size", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no invoice was issued" in result.output
