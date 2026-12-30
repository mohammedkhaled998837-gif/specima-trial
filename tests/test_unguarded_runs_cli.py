"""`report unguarded-runs` from the command line: the methods, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import METHOD
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
        VALUES ('run-urc-1', 'R-URC1', ?, 'hala', 'completed', '2026-03-05T08:00:00Z',
                '2026-03-05T12:00:00Z')
        """,
        (METHOD,),
    )
    return str(database.path)


def test_the_report_names_the_method(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "unguarded-runs", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "IC-NO3" in result.output
    assert "runs with no control 1 across 1 methods" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "unguarded.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "unguarded-runs",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "IC-NO3" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "unguarded-runs", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no run finished in this window" in result.output
