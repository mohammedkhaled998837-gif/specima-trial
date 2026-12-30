"""`report hold-value` from the command line: the row, the file and the empty window."""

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
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES ('smp-hvc-1', 'S-HVC1', ?, 'groundwater', '2026-03-10T08:00:00Z', 'in_testing',
                  ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES ('tst-hvc-1', 'smp-hvc-1', ?, 'ordered', '2026-03-10T09:00:00Z',
                  '2026-03-12T09:00:00Z', 2750, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO hold_extensions (
            id, sample_test_id, requested_hours, reason, requested_at, requested_by, status
        ) VALUES ('hex-hvc-1', 'tst-hvc-1', 24, 'instrument down', '2026-03-11T09:00:00Z', 'nour',
                  'requested')
        """
    )
    return str(database.path)


def test_the_report_prints_the_client(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "hold-value", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "2750" in result.output


def test_the_report_writes_the_clients_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "holds.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "hold-value",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,tests")


def test_an_unknown_client_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "hold-value",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--client",
            "XX-9",
        ],
    )
    assert result.exit_code == 2, result.output


def test_a_window_without_holds_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "hold-value", "--from", "2026-08-01", "--to", "2026-08-31"],
    )
    assert result.exit_code == 0, result.output
    assert "no test was held" in result.output
