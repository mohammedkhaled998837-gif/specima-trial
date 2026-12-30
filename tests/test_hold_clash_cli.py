"""`report hold-clash` from the command line: the tests, the file and the clean day."""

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
        INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-hck-1', 'S-HCK1', ?, 'wastewater', '2026-03-14T07:00:00Z', 'in_testing',
                '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-hck-1', 'smp-hck-1', ?, 'ordered', '2026-03-14T08:00:00Z',
                '2026-03-19T07:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    return str(database.path)


def test_the_report_prints_the_clashing_tests(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "hold-clash", "--at", "2026-03-14"]
    )
    assert result.exit_code == 0, result.output
    assert "S-HCK1" in result.output
    assert "72" in result.output


def test_the_report_writes_the_tests_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "clash.csv"
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "hold-clash", "--at", "2026-03-14", "--out", str(target)]
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("sample,matrix,method")


def test_a_day_with_no_clash_says_so(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "hold-clash", "--at", "2026-03-13"]
    )
    assert result.exit_code == 0, result.output
    assert "no open test is promised" in result.output


def test_an_unknown_client_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "hold-clash", "--at", "2026-03-14", "--client", "NOPE"]
    )
    assert result.exit_code == 2
