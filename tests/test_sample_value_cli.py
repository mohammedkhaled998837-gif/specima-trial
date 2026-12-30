"""`report sample-value` from the command line: the months, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute("UPDATE clients SET code = 'SV-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-sv-1', 'S-SV1', ?, 'drinking_water', '2026-02-05T08:00:00Z', 'registered',
                  ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-sv-1', 'smp-sv-1', ?, 'ordered', '2026-02-05T08:00:00Z',
                  '2026-02-15T08:00:00Z', 5000, 0)
        """,
        (METHOD_ANALYTE,),
    )
    return str(database.path)


def test_the_report_prints_the_value_per_sample(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "sample-value", "--from", "2026-02-01", "--to", "2026-02-28"],
    )
    assert result.exit_code == 0, result.output
    assert "SV-1" in result.output
    assert "5000" in result.output


def test_the_report_writes_the_months_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "value.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "sample-value",
            "--from",
            "2026-02-01",
            "--to",
            "2026-02-28",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,month,samples")


def test_a_window_without_samples_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "sample-value", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no sample was collected" in result.output
