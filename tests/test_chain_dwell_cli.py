"""`report chain-dwell` from the command line: the clients, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('smp-cdc-1', 'S-CDC1', ?, 'soil', '2026-03-01T07:00:00Z', '2026-03-02T09:00:00Z',
                'released', '2026-03-02T09:00:00Z', '2026-03-09T09:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-cdc-1', 'smp-cdc-1', ?, 'released', '2026-03-02T09:00:00Z',
                '2026-03-07T09:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status, verified_at, verified_by)
        VALUES ('res-cdc-1', 'tst-cdc-1', '1.0', 'none', 1, '2026-03-05T10:00:00Z', 'hala',
                'released', '2026-03-07T10:00:00Z', 'omar')
        """
    )
    return str(database.path)


def test_the_report_names_the_client_and_the_stretches(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "chain-dwell", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in result.output
    assert "samples received 1 across 1 clients" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "dwell.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "chain-dwell",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "NW-1" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "chain-dwell", "--from", "2026-06-01", "--to", "2026-06-30"],
    )
    assert result.exit_code == 0, result.output
    assert "no sample was booked in during this window" in result.output
