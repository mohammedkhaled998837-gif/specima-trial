"""`report receipt-weekday` from the command line: the week, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                              created_at)
        VALUES ('pay-rwc', 'RC-RWC', ?, '2026-03-19', 7000, 'bank_transfer', 'received',
                '2026-03-19T00:00:00Z')
        """,
        (CLIENT,),
    )
    return str(database.path)


def test_the_report_prints_the_week(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "receipt-weekday",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Thursday" in result.output


def test_the_report_writes_the_week_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "receipts.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "receipt-weekday",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("weekday,receipts,amount_cents")


def test_a_window_with_no_payment_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "receipt-weekday",
            "--from",
            "2026-12-01",
            "--to",
            "2026-12-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no payment was received in this window" in result.output
