"""`report client-matrix` from the command line: the shapes, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    for index, matrix in enumerate(("groundwater", "groundwater", "soil"), start=1):
        stamp = f"2026-03-1{index}T08:00:00Z"
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'received', ?, ?)
            """,
            (f"s-cmc-{index}", f"S-CMC{index}", CLIENT, matrix, stamp, stamp, stamp, stamp),
        )
    return str(database.path)


def test_the_report_prints_each_matrix(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "client-matrix", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "groundwater" in result.output
    assert "soil" in result.output
    assert "NW-1" in result.output


def test_the_report_writes_the_shapes_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "shapes.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "client-matrix",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,matrix")


def test_a_window_with_no_intake_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "client-matrix", "--from", "2026-07-01", "--to", "2026-07-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no client sent a sample in this window" in result.output
