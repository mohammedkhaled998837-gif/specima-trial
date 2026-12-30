"""The slip that goes to the bank: one day, one route, one total.

The slip is read against the envelope, so the tests that matter are that only that day's money
for that route is on it, that a reversed payment is not, and that the total is the sum of the
items it prints.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.deposit_slip import deposit_slip

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _payment(
    database: Database,
    *,
    suffix: str,
    on: str,
    cents: int,
    method: str = "cash",
    status: str = "received",
) -> None:
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            new_id("pay", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"PAY-{suffix}",
            lab_setup.CLIENT,
            on,
            cents,
            method,
            status,
            NOW,
        ),
    )


def test_the_slip_holds_one_day_of_one_route(database: Database) -> None:
    _payment(database, suffix="a", on="2026-03-02", cents=5_000)
    _payment(database, suffix="b", on="2026-03-02", cents=1_500)
    _payment(database, suffix="c", on="2026-03-02", cents=9_000, method="bank_transfer")
    _payment(database, suffix="d", on="2026-03-03", cents=7_000)
    slip = deposit_slip(database, on="2026-03-02", method="cash")
    assert slip["payments"] == 2
    assert slip["total_cents"] == 6_500
    assert [item["reference"] for item in slip["items"]] == ["PAY-a", "PAY-b"]


def test_a_reversed_payment_is_not_on_the_slip(database: Database) -> None:
    _payment(database, suffix="e", on="2026-03-02", cents=5_000, status="reversed")
    slip = deposit_slip(database, on="2026-03-02", method="cash")
    assert slip["payments"] == 0
    assert slip["total_cents"] == 0


def test_the_total_is_the_sum_of_the_items(database: Database) -> None:
    for index, cents in enumerate((100, 250, 999)):
        _payment(database, suffix=f"f{index}", on="2026-03-02", cents=cents)
    slip = deposit_slip(database, on="2026-03-02", method="cash")
    assert slip["total_cents"] == sum(item["amount_cents"] for item in slip["items"])


def test_an_unknown_route_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="unknown payment method"):
        deposit_slip(database, on="2026-03-02", method="carrier-pigeon")
