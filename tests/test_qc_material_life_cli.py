"""`report qc-material-life` from the command line: the lots, the file and the empty window."""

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
        VALUES ('run-qmlc-1', 'R-QMLC1', ?, 'hala', 'completed', ?, ?)
        """,
        (METHOD, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict)
        VALUES ('qcr-qmlc-1', 'run-qmlc-1', ?, ?, '10.2', '2026-03-10T08:00:00Z', 'hala', 'pass')
        """,
        (QC_MATERIAL, METHOD_ANALYTE),
    )
    return str(database.path)


def test_the_report_prints_the_lots(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qc-material-life",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "QC-NORM" in result.output
    assert "L-77" in result.output


def test_the_report_writes_the_lots_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "lots.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qc-material-life",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("material,lot,level")


def test_a_window_with_no_control_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qc-material-life",
            "--from",
            "2026-05-01",
            "--to",
            "2026-05-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no control lot was used in this window" in result.output
