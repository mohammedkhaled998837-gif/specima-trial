"""`report verification-lag` from the command line: the queues, the file and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        SELECT 'smp-vlc-1', 'S-VLC1', id, 'groundwater', '2026-03-14T07:00:00Z', 'in_testing',
               '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z'
        FROM clients LIMIT 1
        """
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-vlc-1', 'smp-vlc-1', ?, 'resulted', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-vlc-1', 'tst-vlc-1', '1.0', 'none', 1, '2026-03-16T08:00:00Z', 'hala',
                'draft')
        """
    )
    return str(database.path)


def test_the_report_prints_the_queue(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "verification-lag",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "hala" in result.output
    assert "results waiting" in result.output


def test_the_report_writes_the_queues_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "lag.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "verification-lag",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("analyst,entered,verified")


def test_a_window_with_no_result_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "verification-lag",
            "--from",
            "2026-05-01",
            "--to",
            "2026-05-31",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "no result was entered in this window" in result.output
