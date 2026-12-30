"""`report run-verdicts` from the command line: the methods, the file and the empty window."""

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
        VALUES ('run-rvc-1', 'R-RVC1', ?, 'hala', 'completed', ?, ?)
        """,
        (METHOD, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict)
        VALUES ('qcr-rvc-1', 'run-rvc-1', ?, ?, '10.0', '2026-03-15T08:00:00Z', 'hala', 'fail')
        """,
        (QC_MATERIAL, METHOD_ANALYTE),
    )
    return str(database.path)


def test_the_report_prints_the_verdicts(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "run-verdicts", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "controls failed" in result.output
    assert "10000" in result.output


def test_the_report_writes_the_methods_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "verdicts.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "run-verdicts",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("method,name,runs")


def test_a_window_with_no_control_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "run-verdicts", "--from", "2026-05-01", "--to", "2026-05-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no control was recorded in this window" in result.output
