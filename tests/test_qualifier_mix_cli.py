"""`report qualifier-mix` from the command line: the methods, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    for index, qualifier in enumerate(["non_detect", "estimated"], start=1):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                                 updated_at)
            VALUES (?, ?, ?, 'groundwater', '2026-03-14T07:00:00Z', 'resulted',
                    '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
            """,
            (f"smp-qmc-{index}", f"S-QMC{index}", CLIENT),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'resulted', '2026-03-14T08:00:00Z', '2026-03-17T08:00:00Z', 3300, 0)
            """,
            (f"tst-qmc-{index}", f"smp-qmc-{index}", METHOD_ANALYTE),
        )
        database.execute(
            """
            INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                                 entered_by, status, verified_at, verified_by)
            VALUES (?, ?, '1.0', ?, 1, '2026-03-15T08:00:00Z', 'hala', 'verified',
                    '2026-03-15T10:00:00Z', 'omar')
            """,
            (f"res-qmc-{index}", f"tst-qmc-{index}", qualifier),
        )
    return str(database.path)


def test_the_report_names_the_method(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "qualifier-mix", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "results recorded 2 across 1 methods" in result.output
    assert "5000" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "qualifiers.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "qualifier-mix",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "non_detect" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "qualifier-mix", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no result was recorded in this window" in result.output
