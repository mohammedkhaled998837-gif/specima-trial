"""`report permit-limits` from the command line: the limits, the file and the empty day."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import ANALYTE, CLIENT, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO sites (id, code, client_id, name, matrix, created_at)
        VALUES ('sit-plc-1', 'SITE-PLC', ?, 'Borehole 3', 'groundwater', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO permit_limits (id, site_id, analyte_id, comparison, upper_value, unit,
                                   effective_from, created_at)
        VALUES ('pl-plc-1', 'sit-plc-1', ?, 'max', '20', 'mg/l', '2026-01-01', ?)
        """,
        (ANALYTE, NOW),
    )
    return str(database.path)


def test_the_report_prints_the_limits(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "permit-limits", "--at", "2026-03-14"]
    )
    assert result.exit_code == 0, result.output
    assert "SITE-PLC" in result.output
    assert "<= 20 mg/l" in result.output


def test_the_report_writes_the_limits_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "limits.csv"
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "permit-limits", "--at", "2026-03-14", "--out", str(target)],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("site,site_name,analyte")


def test_a_day_with_no_limit_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "permit-limits", "--at", "2025-06-01"]
    )
    assert result.exit_code == 0, result.output
    assert "no permit limit is in force that day" in result.output


def test_an_unknown_site_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "permit-limits", "--at", "2026-03-14", "--site", "NOPE"],
    )
    assert result.exit_code == 2
