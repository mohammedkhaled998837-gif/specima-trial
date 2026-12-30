"""`report qc-expired` from the command line: the controls, the file and the clean window."""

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
        VALUES ('run-qcx-1', 'R-QCX1', ?, 'hala', 'completed', ?, ?)
        """,
        (METHOD, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict)
        VALUES ('qcr-qcx-1', 'run-qcx-1', ?, ?, '10.4', '2026-03-20T08:00:00Z', 'hala', 'pass')
        """,
        (QC_MATERIAL, METHOD_ANALYTE),
    )
    database.execute(
        "UPDATE qc_materials SET expiry_on = '2026-03-15' WHERE id = ?", (QC_MATERIAL,)
    )
    return str(database.path)


def test_the_report_prints_the_expired_controls(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "qc-expired", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "QC-NORM" in result.output
    assert "R-QCX1" in result.output


def test_the_report_writes_the_controls_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "expired.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qc-expired",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("at,material,lot")


def test_a_clean_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "qc-expired", "--from", "2026-03-01", "--to", "2026-03-19"],
    )
    assert result.exit_code == 0, result.output
    assert "no control was run on an expired material" in result.output
