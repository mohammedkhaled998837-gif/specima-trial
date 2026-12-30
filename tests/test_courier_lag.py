"""Who hands the samples over, and how long they took."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT
from specima.errors import InputError
from specima.store.courier_lag import courier_lag
from specima.store.db import Database


@pytest.fixture
def bench(database: Database) -> Database:
    for index, (day, counterparty) in enumerate(
        [("2026-03-02", "Delta Couriers"), ("2026-03-05", "Delta Couriers"), ("2026-03-03", None)],
        start=1,
    ):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, 'soil', '2026-03-01T07:00:00Z', ?, 'received',
                    '2026-03-01T07:00:00Z', '2026-03-01T07:00:00Z')
            """,
            (f"smp-cl-{index}", f"S-CL{index}", CLIENT, f"{day}T09:00:00Z"),
        )
        database.execute(
            """
            INSERT INTO custody_events (id, sample_id, at, actor, action, counterparty, note)
            VALUES (?, ?, ?, 'nour', 'received', ?, NULL)
            """,
            (f"cst-cl-{index}", f"smp-cl-{index}", f"{day}T09:00:00Z", counterparty),
        )
    return database


def test_each_hand_over_is_counted_apart(bench: Database) -> None:
    rows = courier_lag(bench, since="2026-03-01", until="2026-03-31")
    by_name = {row["counterparty"]: row for row in rows}
    assert by_name["Delta Couriers"]["samples"] == 2
    assert by_name["Delta Couriers"]["mean_days"] == 2.5
    assert by_name["Delta Couriers"]["worst_days"] == 4
    assert by_name["Delta Couriers"]["late"] == 1
    assert by_name["-"]["samples"] == 1
    assert by_name["-"]["mean_days"] == 2.0


def test_the_slowest_hand_over_comes_first(bench: Database) -> None:
    rows = courier_lag(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["counterparty"] == "Delta Couriers"


def test_a_horizon_that_is_not_a_count_is_refused(bench: Database) -> None:
    with pytest.raises(InputError):
        courier_lag(bench, since="2026-03-01", until="2026-03-31", horizon_days=-1)
