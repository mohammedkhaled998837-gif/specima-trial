"""`report qc-chart` from the command line: the points, the file and the quiet window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
        VALUES ('run-qck-1', 'R-QCK1', ?, 'hala', 'completed', ?, ?)
        """,
        (METHOD, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict)
        VALUES ('qcr-qck-1', 'run-qck-1', ?, ?, '13.5', '2026-03-14T08:00:00Z', 'hala', 'warn')
        """,
        (QC_MATERIAL, METHOD_ANALYTE),
    )
    return str(database.path)


def test_the_report_prints_the_points(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "qc-chart", "--from", "2026-03-01", "--to", "2026-03-31"]
    )
    assert result.exit_code == 0, result.output
    assert "QC-NORM" in result.output
    assert "350" in result.output
    assert "warn" in result.output


def test_the_report_writes_the_points_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "chart.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qc-chart",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("at,material,level,method")


def test_a_window_with_no_control_reads_as_empty(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "qc-chart", "--from", "2026-05-01", "--to", "2026-05-31"]
    )
    assert result.exit_code == 0, result.output
    assert "no control result in this window" in result.output


def test_an_unknown_material_prints_nothing(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qc-chart",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--material",
            "QC-NOPE",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no control result in this window" in result.output
