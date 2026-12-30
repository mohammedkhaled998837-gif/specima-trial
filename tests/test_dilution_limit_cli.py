"""`report dilution-limit` from the command line: the results, the file and the clean window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import ANALYTE, CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO sites (id, code, client_id, name, matrix, created_at)
        VALUES ('sit-dlc-1', 'SITE-DLC', ?, 'Borehole 9', 'groundwater', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO permit_limits (id, site_id, analyte_id, comparison, upper_value, unit,
                                   effective_from, created_at)
        VALUES ('pl-dlc-1', 'sit-dlc-1', ?, 'max', '1.0', 'mg/l', '2026-01-01', ?)
        """,
        (ANALYTE, NOW),
    )
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, site_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-dlc-1', 'S-DLC1', ?, 'sit-dlc-1', 'groundwater', '2026-03-14T07:00:00Z',
                'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-dlc-1', 'smp-dlc-1', ?, 'released', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-dlc-1', 'tst-dlc-1', '0.5', 'none', 20, '2026-03-15T09:00:00Z', 'hala',
                'released')
        """
    )
    database.execute(
        "UPDATE method_analytes SET reporting_limit = '0.2', unit = 'mg/l' WHERE id = ?",
        (METHOD_ANALYTE,),
    )
    return str(database.path)


def test_the_report_prints_the_results(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "dilution-limit",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "S-DLC1" in result.output
    assert "4" in result.output


def test_the_report_writes_the_results_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "dilution.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "dilution-limit",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("sample,collected_at,analyte")


def test_a_clean_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "dilution-limit",
            "--from",
            "2026-04-01",
            "--to",
            "2026-04-30",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no diluted result reports above its permit limit" in result.output
