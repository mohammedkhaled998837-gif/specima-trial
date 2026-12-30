"""`report payment-mix` from the command line: the methods, the file and the empty window."""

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
    database.execute("UPDATE clients SET code = 'PM-1' WHERE id = ?", (CLIENT,))
    for suffix, amount, method in (("1", 6000, "bank_transfer"), ("2", 2000, "card")):
        database.execute(
            """
            INSERT INTO payments (
                id, reference, client_id, received_on, amount_cents, method, status, created_at
            ) VALUES (?, ?, ?, '2026-02-05', ?, ?, 'received', ?)
            """,
            (f"pay-pm-{suffix}", f"REF-PM{suffix}", CLIENT, amount, method, NOW),
        )
    return str(database.path)


def test_the_report_prints_the_methods(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "payment-mix", "--from", "2026-01-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "bank_transfer" in result.output
    assert "7500" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "mix.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "payment-mix",
            "--from",
            "2026-01-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,quarter,method")


def test_a_window_without_money_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "payment-mix", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no money was received" in result.output
