"""`report qc-loss` from the command line: the row, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, QC_MATERIAL, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-qcc-1', 'S-QCC1', ?, 'groundwater', '2026-03-10T08:00:00Z', 'in_testing',
                  ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-qcc-1', 'smp-qcc-1', ?, 'ordered', '2026-03-10T09:00:00Z',
                  '2026-03-12T09:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO runs (
            id, code, method_id, analyst, status, started_at, created_at, updated_at
        ) VALUES ('run-qcc-1', 'R-QCC1', ?, 'hala', 'completed', '2026-03-11T07:00:00Z', ?, ?)
        """,
        (METHOD, NOW, NOW),
    )
    database.execute(
        "INSERT INTO run_tests (run_id, sample_test_id, position) VALUES ('run-qcc-1',"
        " 'tst-qcc-1', 1)"
    )
    database.execute(
        """
        INSERT INTO qc_results (
            id, run_id, qc_material_id, method_analyte_id, value,
            entered_at, entered_by, verdict, rule
        ) VALUES ('qcr-qcc-1', 'run-qcc-1', ?, ?, '1.0', ?, 'hala', 'fail', '1-3s')
        """,
        (QC_MATERIAL, METHOD_ANALYTE, NOW),
    )
    return str(database.path)


def test_the_report_prints_the_method(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "qc-loss", "--from", "2026-03-01", "--to", "2026-03-31"]
    )
    assert result.exit_code == 0, result.output
    assert "IC-NO3" in result.output
    assert "3300" in result.output


def test_the_report_writes_the_methods_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "loss.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qc-loss",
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


def test_a_clean_month_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "qc-loss", "--from", "2026-05-01", "--to", "2026-05-31"]
    )
    assert result.exit_code == 0, result.output
    assert "no run failed its controls" in result.output
