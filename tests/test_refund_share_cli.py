"""`report refund-share` from the command line: the months, the file and the empty window."""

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
    database.execute("UPDATE clients SET code = 'RF-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES ('pay-rf-1', 'REF-RF1', ?, '2026-02-05', 8000, 'bank_transfer', 'received', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_refunds (
            id, payment_id, amount_cents, method, refunded_on, reason, created_at
        ) VALUES ('rfd-rf-1', 'pay-rf-1', 2000, 'bank_transfer', '2026-02-12', 'duplicate', ?)
        """,
        (NOW,),
    )
    return str(database.path)


def test_the_report_prints_the_share(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "refund-share", "--from", "2026-02-01", "--to", "2026-02-28"],
    )
    assert result.exit_code == 0, result.output
    assert "RF-1" in result.output
    assert "2500" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "refunds.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "refund-share",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,month,received_cents")


def test_a_window_without_money_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "refund-share", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no money came in" in result.output
