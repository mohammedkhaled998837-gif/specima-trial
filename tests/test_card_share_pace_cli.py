"""`report card-share-pace` from the command line: the months, the file and the quiet month."""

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
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES ('pay-csc-1', 'R-CSC-1', ?, '2026-03-04', 6000, 'card', 'received', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES ('pay-csc-2', 'R-CSC-2', ?, '2026-03-05', 2000, 'bank_transfer', 'received', ?)
        """,
        (CLIENT, NOW),
    )
    return str(database.path)


def test_the_report_prints_the_months(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "card-share-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "2026-03" in result.output
    assert "cents by card" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "card.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "card-share-pace",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("month,prior_month,receipts")


def test_a_month_with_no_receipts_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "card-share-pace",
            "--from",
            "2026-05-01",
            "--to",
            "2026-05-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "nothing was received in this window" in result.output
