"""`report price-gap` from the command line: the table, and the file it writes.

The store test proves the figures; these prove the office can read them - on screen, into a file it
can send, and narrowed to one account.
"""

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
    handle = database
    handle.execute(
        "UPDATE clients SET code = 'PG-1', name = 'Price Gap Ltd' WHERE id = ?",
        (CLIENT,),
    )
    handle.execute(
        """
        INSERT INTO price_lists (id, client_id, name, effective_from, created_at)
        VALUES ('prl-1', ?, '2026', '2026-02-01', ?)
        """,
        (CLIENT, NOW),
    )
    handle.execute(
        """
        INSERT INTO price_list_items (id, price_list_id, method_analyte_id, price_cents)
        VALUES ('pli-1', 'prl-1', ?, 2000)
        """,
        (METHOD_ANALYTE,),
    )
    return str(handle.path)


def test_the_report_prints_the_gap(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "price-gap", "--at", "2026-10-31"]
    )
    assert result.exit_code == 0, result.output
    assert "PG-1" in result.output
    assert "-2000" in result.output


def test_the_report_writes_the_rows_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "gaps.csv"
    result = CliRunner().invoke(
        main,
        ["--db", db_path, "report", "price-gap", "--at", "2026-10-31", "--out", str(target)],
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("client,name,items,catalog_cents")


def test_an_account_without_a_price_list_prints_the_empty_message(db_path: str) -> None:
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "price-gap", "--at", "2026-01-31"]
    )
    assert result.exit_code == 0, result.output
    assert "no negotiated price is in force" in result.output
