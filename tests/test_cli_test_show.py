"""`test show` prints the row and, when there is one, the reason it stopped.

A cancelled test keeps its row and its reason lives on the audit entry. The command printed the row
without it, so the operator had to read the log.
"""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


@pytest.fixture
def test_id(database: Database) -> str:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: b"z" * 10)
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, 'S-SHOW', ?, 'groundwater', '2026-10-01', '2026-10-01', 1, 'received', ?, ?)
        """,
        (sample, CLIENT, NOW, NOW),
    )
    created = new_id("tst", clock=CLOCK, random_source=lambda _: b"y" * 10)
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'ordered', '2026-10-02T09:00:00Z', '2026-10-09', 2500, 1)
        """,
        (created, sample, METHOD_ANALYTE),
    )
    return created


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_an_open_test_prints_its_row(database: Database, test_id: str) -> None:
    result = _run(database, "test", "show", test_id)
    assert result.exit_code == 0
    assert "S-SHOW" in result.output
    assert "reason" not in result.output


def test_a_cancelled_test_prints_its_reason(database: Database, test_id: str) -> None:
    _run(database, "test", "cancel", test_id, "--reason", "client withdrew")
    result = _run(database, "test", "show", test_id)
    assert result.exit_code == 0
    assert "client withdrew" in result.output


def test_an_unknown_test_is_refused(database: Database) -> None:
    result = _run(database, "test", "show", "tst-000000000000")
    assert result.exit_code != 0
