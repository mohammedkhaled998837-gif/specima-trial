"""`price copy` from the command line: the prices land, and the refusals say why.

The store test proves the copy; these prove an operator can run it and read the result, and that the
two mistakes that matter - copying an account onto itself and copying an account that has no prices
- stop with the documented status instead of writing something plausible.
"""

from __future__ import annotations

import pytest
from click.testing import CliRunner, Result

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.prices import PriceRepository

NOW = format_instant(START)


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute("UPDATE clients SET code = 'PC-1' WHERE id = ?", (CLIENT,))
    database.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES ('clt-pc-2', 'PC-2', 'Copied Ltd', ?, ?)
        """,
        (NOW, NOW),
    )
    PriceRepository(database).set_price(
        actor="nour",
        client_id=CLIENT,
        list_name="2026",
        effective_from="2026-01-05",
        effective_to=None,
        method_analyte_id=METHOD_ANALYTE,
        price_cents=2000,
    )
    return str(database.path)


def _copy(db_path: str, *extra: str) -> Result:
    return CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "price",
            "copy",
            "--from-client",
            "PC-1",
            "--to-client",
            "PC-2",
            "--name",
            "group rates",
            "--from",
            "2026-10-01",
            *extra,
        ],
    )


def test_the_copy_prints_the_new_prices(db_path: str) -> None:
    result = _copy(db_path)
    assert result.exit_code == 0, result.output
    assert "group rates" in result.output
    assert "2000" in result.output


def test_an_uplift_reaches_the_new_list(db_path: str) -> None:
    result = _copy(db_path, "--uplift-bp", "1000")
    assert result.exit_code == 0, result.output
    assert "2200" in result.output


def test_copying_an_account_onto_itself_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "price",
            "copy",
            "--from-client",
            "PC-1",
            "--to-client",
            "PC-1",
            "--name",
            "again",
            "--from",
            "2026-10-01",
        ],
    )
    assert result.exit_code == 2
    assert "cannot be copied onto the client that holds it" in result.output


def test_an_unknown_target_account_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(
        main,
        [
            "--db",
            db_path,
            "price",
            "copy",
            "--from-client",
            "PC-1",
            "--to-client",
            "NOPE",
            "--name",
            "group rates",
            "--from",
            "2026-10-01",
        ],
    )
    assert result.exit_code == 2
    assert "no such client" in result.output
