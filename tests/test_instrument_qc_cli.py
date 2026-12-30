"""`report instrument-qc` from the command line: the verdicts, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO instruments (id, code, name, status, created_at, updated_at)
        VALUES ('ins-iqc', 'IC-9', 'IC unit nine', 'active', '2026-01-01T00:00:00Z',
                '2026-01-01T00:00:00Z')
        """
    )
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, instrument_id, analyst, status, created_at,
                          updated_at)
        VALUES ('run-iqc', 'R-IQC', ?, 'ins-iqc', 'hala', 'completed', '2026-03-10T08:00:00Z',
                '2026-03-10T12:00:00Z')
        """,
        (METHOD,),
    )
    database.execute(
        """
        INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value, entered_at,
                                entered_by, verdict)
        VALUES ('qc-iqc', 'run-iqc', ?, ?, '10.0', '2026-03-10T09:00:00Z', 'hala', 'warn')
        """,
        (QC_MATERIAL, METHOD_ANALYTE),
    )
    return str(database.path)


def test_the_report_prints_the_instruments(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "instrument-qc", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "IC-9" in result.output
    assert "off_target_bp" in result.output


def test_the_report_writes_the_instruments_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "verdicts.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "instrument-qc",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("instrument,name,controls")


def test_a_window_with_no_control_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "instrument-qc", "--from", "2026-12-01", "--to", "2026-12-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no control was recorded on an instrument in this window" in result.output
