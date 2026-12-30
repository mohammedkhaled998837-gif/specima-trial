"""The control-material report: what each material did in a window."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


def _seed(db_path: Path) -> None:
    """Two controls on one material: one pass, one failure on the 1-3s rule."""
    database = Database(db_path, CLOCK).open()
    now = format_instant(START)
    client_id, method_id, material_id, method_analyte_id = (
        new_id("clt", clock=CLOCK),
        new_id("mth", clock=CLOCK),
        new_id("qcm", clock=CLOCK),
        new_id("mta", clock=CLOCK),
    )
    analyte_id = new_id("ana", clock=CLOCK)
    database.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (client_id, now, now),
    )
    database.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (analyte_id, now),
    )
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (method_id, now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (method_analyte_id, method_id, analyte_id, now),
    )
    database.execute(
        """
        INSERT INTO qc_materials (id, code, lot, level, method_id, expiry_on, created_at)
        VALUES (?, 'QC-LOW', 'L-1', 'low', ?, '2027-01-01', ?)
        """,
        (material_id, method_id, now),
    )
    for verdict, rule in (("pass", None), ("fail", "1-3s")):
        run_id = new_id("run", clock=CLOCK)
        database.execute(
            """
            INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
            VALUES (?, ?, ?, 'hala', 'completed', ?, ?)
            """,
            (run_id, f"R-{run_id[-4:]}", method_id, now, now),
        )
        database.execute(
            """
            INSERT INTO qc_results (
                id, run_id, qc_material_id, method_analyte_id, value,
                entered_at, entered_by, verdict, rule
            ) VALUES (?, ?, ?, ?, '1.0', ?, 'hala', ?, ?)
            """,
            (
                new_id("qcr", clock=CLOCK),
                run_id,
                material_id,
                method_analyte_id,
                now,
                verdict,
                rule,
            ),
        )
    database.close()


def test_the_report_counts_controls_by_verdict(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    _seed(db_path)
    result = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "--json",
            "report",
            "qc",
            "--from",
            "2026-03-01T00:00:00Z",
            "--to",
            "2026-04-01T00:00:00Z",
        ],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert len(payload) == 1
    assert payload[0]["material"] == "QC-LOW"
    assert payload[0]["controls"] == 2
    assert payload[0]["passed"] == 1
    assert payload[0]["failed"] == 1
    assert payload[0]["last_rule"] == "1-3s"


def test_a_window_without_controls_is_empty(runner: CliRunner, tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner.invoke(main, ["--db", str(db_path), "db", "init"])
    _seed(db_path)
    result = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "--json",
            "report",
            "qc",
            "--from",
            "2026-06-01T00:00:00Z",
            "--to",
            "2026-07-01T00:00:00Z",
        ],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == []
