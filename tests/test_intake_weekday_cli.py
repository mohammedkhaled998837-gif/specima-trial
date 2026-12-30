"""`report intake-weekday` from the command line: the days, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    for index, day in enumerate(["2026-03-02", "2026-03-05"], start=1):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, 'soil', ?, ?, 'received', ?, ?)
            """,
            (
                f"smp-iwc-{index}",
                f"S-IWC{index}",
                CLIENT,
                f"{day}T07:00:00Z",
                f"{day}T09:00:00Z",
                f"{day}T09:00:00Z",
                f"{day}T09:00:00Z",
            ),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'ordered', ?, ?, 3300, 0)
            """,
            (
                f"tst-iwc-{index}",
                f"smp-iwc-{index}",
                METHOD_ANALYTE,
                f"{day}T09:00:00Z",
                f"{day}T21:00:00Z",
            ),
        )
    return str(database.path)


def test_the_report_names_the_weekdays(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "intake-weekday", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "Monday" in result.output
    assert "Thursday" in result.output
    assert "samples received 2 across 2 weekdays" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "week.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "intake-weekday",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Monday" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "intake-weekday", "--from", "2026-12-01", "--to", "2026-12-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no sample was booked in during this window" in result.output
