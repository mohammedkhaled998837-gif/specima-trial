"""`report client-cancel` from the command line: the shares, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    stamp = "2026-03-10T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('s-ccc-1', 'S-CCC1', ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (CLIENT, stamp, stamp, stamp, stamp),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, cancelled_reason)
        VALUES ('t-ccc-1', 's-ccc-1', ?, 'cancelled', ?, '2026-03-12T08:00:00Z', 2500, 'changed')
        """,
        (METHOD_ANALYTE, stamp),
    )
    return str(database.path)


def test_the_report_prints_the_shares(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "client-cancel", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "cancel_bp" in result.output


def test_the_report_writes_the_shares_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "cancelled.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-cancel",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,tests")


def test_a_window_with_no_order_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "client-cancel", "--from", "2026-10-01", "--to", "2026-10-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no client ordered a test in this window" in result.output
