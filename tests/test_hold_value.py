"""What the hold queue is worth: the tests waiting on a decision and the money behind them."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.errors import NotFoundError
from specima.store.db import Database
from specima.store.hold_value import hold_value

NOW = format_instant(START)


def _held_test(
    database: Database,
    *,
    suffix: str,
    cents: int,
    status: str = "ordered",
    decision: str = "requested",
) -> str:
    sample = f"smp-hv-{suffix}"
    test = f"tst-hv-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-03-10T08:00:00Z', 'in_testing', ?, ?)
        """,
        (sample, f"S-HV{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, '2026-03-10T09:00:00Z', '2026-03-12T09:00:00Z', ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, status, cents),
    )
    database.execute(
        """
        INSERT INTO hold_extensions (
            id, sample_test_id, requested_hours, reason, requested_at, requested_by, status
        ) VALUES (?, ?, 24, 'instrument down', '2026-03-11T09:00:00Z', 'nour', ?)
        """,
        (f"hex-hv-{suffix}", test, decision),
    )
    return test


@pytest.fixture
def bench(database: Database) -> Database:
    _held_test(database, suffix="1", cents=2500)
    _held_test(database, suffix="2", cents=1500, decision="approved")
    return database


def test_the_queue_carries_the_price_of_every_held_test(bench: Database) -> None:
    rows = hold_value(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["tests"] == 2
    assert rows[0]["undecided"] == 1
    assert rows[0]["value_cents"] == 4000


def test_a_released_test_is_waiting_on_nothing(bench: Database) -> None:
    _held_test(bench, suffix="3", cents=900, status="released")
    rows = hold_value(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["value_cents"] == 4000


def test_the_queue_can_be_read_for_one_client(bench: Database) -> None:
    rows = hold_value(bench, since="2026-03-01", until="2026-03-31", client_code="NW-1")
    assert len(rows) == 1
    assert rows[0]["value_cents"] == 4000


def test_an_unknown_client_is_refused(bench: Database) -> None:
    with pytest.raises(NotFoundError) as refused:
        hold_value(bench, since="2026-03-01", until="2026-03-31", client_code="XX-9")
    assert "XX-9" in str(refused.value)


def test_a_window_without_requests_has_no_rows(bench: Database) -> None:
    assert hold_value(bench, since="2026-07-01", until="2026-07-31") == []


def test_a_second_extension_does_not_count_the_test_twice(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO hold_extensions (
            id, sample_test_id, requested_hours, reason, requested_at, requested_by, status
        ) VALUES ('hex-hv-1b', 'tst-hv-1', 48, 'instrument down', '2026-03-12T09:00:00Z', 'nour',
                  'requested')
        """
    )
    rows = hold_value(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["tests"] == 2
    assert rows[0]["undecided"] == 1
    assert rows[0]["value_cents"] == 4000
