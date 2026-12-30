"""`report analyst-mix` from the command line: the people, the footer and the empty window."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE
from specima.cli.main import main
from specima.store.db import Database


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-amc-1', 'S-AMC1', ?, 'soil', '2026-03-14T07:00:00Z', 'in_testing',
                '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-amc-1', 'smp-amc-1', ?, 'resulted', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO custody_events (id, sample_id, at, actor, action, counterparty, note)
        VALUES ('cst-amc-1', 'smp-amc-1', '2026-03-14T08:30:00Z', 'nour', 'received', 'driver',
                NULL)
        """
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status, verified_at, verified_by)
        VALUES ('res-amc-1', 'tst-amc-1', '1.0', 'none', 1, '2026-03-15T08:00:00Z', 'hala',
                'verified', '2026-03-15T10:00:00Z', 'omar')
        """
    )
    database.execute(
        """
        INSERT INTO runs (id, code, method_id, analyst, status, created_at, updated_at)
        VALUES ('run-amc-1', 'R-AMC1', ?, 'hala', 'completed', '2026-03-14T09:00:00Z',
                '2026-03-14T09:00:00Z')
        """,
        (METHOD,),
    )
    return str(database.path)


def test_the_report_names_every_person(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "analyst-mix", "--from", "2026-03-01", "--to", "2026-03-31"],
    )
    assert result.exit_code == 0, result.output
    assert "hala" in result.output
    assert "nour" in result.output
    assert "omar" in result.output
    assert "work items 4 across 3 people" in result.output


def test_the_report_writes_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "mix.csv"
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "report",
            "analyst-mix",
            "--from",
            "2026-03-01",
            "--to",
            "2026-03-31",
            "--out",
            str(target),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "hala" in target.read_text()


def test_an_empty_window_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "analyst-mix", "--from", "2026-05-01", "--to", "2026-05-31"],
    )
    assert result.exit_code == 0, result.output
    assert "nobody did any of this work in this window" in result.output
