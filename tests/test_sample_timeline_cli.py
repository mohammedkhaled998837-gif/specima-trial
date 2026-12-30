"""`sample timeline` from the command line: the events, the file and the unknown code."""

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
        VALUES ('smp-tlc-1', 'S-TLC1', ?, 'soil', '2026-03-14T06:00:00Z',
                '2026-03-14T09:00:00Z', 'resulted', '2026-03-14T09:00:00Z',
                '2026-03-15T09:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-tlc-1', 'smp-tlc-1', ?, 'resulted', '2026-03-14T09:30:00Z',
                '2026-03-17T09:30:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-tlc-1', 'tst-tlc-1', '8.1', 'none', 1, '2026-03-15T10:00:00Z', 'hala',
                'draft')
        """
    )
    return str(database.path)


def test_the_report_prints_the_events_in_order(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "sample", "timeline", "S-TLC1"])
    assert result.exit_code == 0, result.output
    assert "registered" in result.output
    assert "entered" in result.output
    assert result.output.index("registered") < result.output.index("entered")


def test_the_report_writes_the_events_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "timeline.csv"
    result = CliRunner().invoke(
        main, ["--db", db_path, "sample", "timeline", "S-TLC1", "--out", str(target)]
    )
    assert result.exit_code == 0, result.output
    header = target.read_text().splitlines()[0]
    assert header.startswith("at,kind,what")


def test_an_unknown_sample_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "sample", "timeline", "S-NOPE"])
    assert result.exit_code == 2
    assert "no such sample" in result.output
