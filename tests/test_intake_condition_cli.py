"""`report intake-condition` from the command line: the clients, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    rows = [
        ("smp-icc-1", "S-ICC1", "12.5", 1),
        ("smp-icc-2", "S-ICC2", None, 0),
    ]
    for sample_id, code, temperature, sealed in rows:
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at,
                                 temperature_c, sealed, status, created_at, updated_at)
            VALUES (?, ?, ?, 'soil', '2026-03-01T07:00:00Z', '2026-03-02T09:00:00Z', ?, ?,
                    'received', '2026-03-02T09:00:00Z', '2026-03-02T09:00:00Z')
            """,
            (sample_id, code, CLIENT, temperature, sealed),
        )
    return str(database.path)


def test_the_report_counts_the_conditions(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "intake-condition",
            "--from",
            "2026-03-02",
            "--to",
            "2026-03-02",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "samples flagged 1 across 1 clients" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "condition.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "intake-condition",
            "--from",
            "2026-03-02",
            "--to",
            "2026-03-02",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "intake-condition",
            "--from",
            "2027-02-01",
            "--to",
            "2027-02-28",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no sample was booked in during this window" in result.output
