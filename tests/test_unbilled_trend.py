"""Whether the unbilled pile is growing, month-end by month-end."""

from __future__ import annotations

import pytest

from billing_setup import seed_release
from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.errors import InputError
from specima.store.db import Database
from specima.store.unbilled_trend import unbilled_trend

NOW = format_instant(START)
HOLD = "2027-06-30T08:00:00Z"  # far after every report day: it must not matter


def _released_never_billed(database: Database, *, suffix: str, cents: int, released: str) -> None:
    sample = f"smp-ut-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-01-05T08:00:00Z', 'released', ?, ?)
        """,
        (sample, f"S-UT{suffix}", CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-01-05T08:00:00Z', ?, ?, 0)
        """,
        (f"tst-ut-{suffix}", sample, METHOD_ANALYTE, HOLD, cents),
    )
    seed_release(database, f"tst-ut-{suffix}", on=released[:10])


@pytest.fixture
def bench(database: Database) -> Database:
    _released_never_billed(database, suffix="1", cents=2000, released="2026-02-10T08:00:00Z")
    _released_never_billed(database, suffix="2", cents=3000, released="2026-03-10T08:00:00Z")
    return database


def test_the_pile_is_read_at_each_month_end(bench: Database) -> None:
    rows = unbilled_trend(bench, at="2026-04-15", months=4)
    assert [row["month"] for row in rows] == ["2026-01", "2026-02", "2026-03", "2026-04"]
    assert rows[0]["value_cents"] == 0
    assert rows[1]["value_cents"] == 2000
    assert rows[2]["value_cents"] == 5000
    assert rows[2]["change_cents"] == 3000
    assert rows[2]["change_bp"] == 15000


def test_a_pile_that_does_not_move_has_a_zero_change(bench: Database) -> None:
    rows = unbilled_trend(bench, at="2026-04-15", months=2)
    assert rows[1]["change_cents"] == 0
    assert rows[1]["change_bp"] == 0


def test_the_trend_can_be_read_for_one_client(bench: Database) -> None:
    rows = unbilled_trend(bench, at="2026-03-31", months=1, client_code="NW-1")
    assert rows[0]["clients"] == 1
    assert rows[0]["tests"] == 2


def test_a_window_of_no_months_is_refused(bench: Database) -> None:
    with pytest.raises(InputError):
        unbilled_trend(bench, at="2026-04-15", months=0)
