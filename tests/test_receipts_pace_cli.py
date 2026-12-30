"""`report receipts-pace` from the command line: the row, the file and the empty window."""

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
    for reference, cents, on in (
        ("RPC-1", 4000, "2025-03-12"),
        ("RPC-2", 6000, "2026-03-12"),
    ):
        database.execute(
            """
            INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method,
                                  status, created_at)
            VALUES (?, ?, ?, ?, ?, 'bank_transfer', 'received', ?)
            """,
            (f"pay-{reference}", reference, CLIENT, on, cents, NOW),
        )
    return str(database.path)


def test_the_report_prints_the_change(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "receipts-pace", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "5000" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "pace.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "receipts-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,prior_month,received_cents")


def test_a_window_without_receipts_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "receipts-pace", "--from", "2026-10-01", "--to", "2026-10-31"],
    )
    assert result.exit_code == 0, result.output
    assert "nothing was received" in result.output
