"""`report qc-warn-streak` from the command line: the streaks, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import METHOD, METHOD_ANALYTE, QC_MATERIAL
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    verdicts = ["warn", "warn", "pass", "warn"]
    for index, verdict in enumerate(verdicts, start=1):
        run_id = f"run-qwsc-{index}"
        day = f"2026-03-{index + 2:02d}"
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', ?, ?)
            """,
            (run_id, f"R-QWSC{index}", METHOD, f"{day}T08:00:00Z", f"{day}T12:00:00Z"),
        )
        database.execute(
            """
            INSERT INTO qc_results (id, run_id, qc_material_id, method_analyte_id, value,
                                    entered_at, entered_by, verdict)
            VALUES (?, ?, ?, ?, '10.1', ?, 'hala', ?)
            """,
            (
                f"qc-qwsc-{index}",
                run_id,
                QC_MATERIAL,
                METHOD_ANALYTE,
                f"{day}T09:00:00Z",
                verdict,
            ),
        )
    return str(database.path)


def test_the_report_prints_the_longest_streak(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "qc-warn-streak", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "IC-NO3" in result.output
    assert "longest_streak" in result.output


def test_the_report_writes_the_methods_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "streaks.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qc-warn-streak",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("method,name,controls")


def test_a_window_with_no_control_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "qc-warn-streak", "--from", "2026-06-01", "--to", "2026-06-30"],
    )
    assert result.exit_code == 0, result.output
    assert "no control was recorded in this window" in result.output
