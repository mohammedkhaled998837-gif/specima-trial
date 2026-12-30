"""`report due-weekday` from the command line: the week, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    stamp = "2026-03-01T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('s-dwc-1', 'S-DWC1', ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (CLIENT, stamp, stamp, stamp, stamp),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents)
        VALUES ('t-dwc-1', 's-dwc-1', ?, 'ordered', ?, '2026-03-20T08:00:00Z', 2500)
        """,
        (METHOD_ANALYTE, stamp),
    )
    return str(database.path)


def test_the_report_prints_the_week(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "due-weekday", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "Friday" in result.output


def test_the_report_writes_the_week_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "week.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "due-weekday",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("weekday,tests,samples")


def test_a_window_with_no_promise_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "due-weekday", "--from", "2026-09-01", "--to", "2026-09-30"],
    )
    assert result.exit_code == 0, result.output
    assert "no test falls due in this window" in result.output
