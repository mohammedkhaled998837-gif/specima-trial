"""The day's receipts against the statement line that should match them.

The difference is the answer, so the tests that matter are that it is the statement minus the
ledger, that a bank fee inside the tolerance closes the day and one outside it does not, and
that a reversed payment is not counted on the ledger side.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.reconcile import reconcile_all, reconcile_day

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


def test_the_difference_is_the_statement_less_the_ledger(database: Database) -> None:
    _payment(database, suffix="a", on="2026-03-02", cents=5_000)
    _payment(database, suffix="b", on="2026-03-02", cents=1_500)
    result = reconcile_day(database, on="2026-03-02", method="cash", statement_cents=6_000)
    assert result["recorded_cents"] == 6_500
    assert result["difference_cents"] == -500
    assert result["matches"] is False


def test_a_bank_fee_inside_the_tolerance_closes_the_day(database: Database) -> None:
    _payment(database, suffix="c", on="2026-03-02", cents=5_000)
    result = reconcile_day(
        database, on="2026-03-02", method="cash", statement_cents=4_900, tolerance_cents=100
    )
    assert result["difference_cents"] == -100
    assert result["matches"] is True


def test_a_gap_outside_the_tolerance_does_not(database: Database) -> None:
    _payment(database, suffix="d", on="2026-03-02", cents=5_000)
    result = reconcile_day(
        database, on="2026-03-02", method="cash", statement_cents=4_900, tolerance_cents=50
    )
    assert result["matches"] is False


def test_a_reversed_payment_is_not_on_the_ledger_side(database: Database) -> None:
    _payment(database, suffix="e", on="2026-03-02", cents=5_000, status="reversed")
    result = reconcile_day(database, on="2026-03-02", method="cash", statement_cents=0)
    assert result["recorded_cents"] == 0
    assert result["matches"] is True


def test_another_route_is_not_in_the_same_line(database: Database) -> None:
    _payment(database, suffix="f", on="2026-03-02", cents=5_000, method="bank_transfer")
    result = reconcile_day(database, on="2026-03-02", method="cash", statement_cents=0)
    assert result["recorded_cents"] == 0
    assert result["payments"] == 0


def test_a_negative_tolerance_is_refused(database: Database) -> None:
    with pytest.raises(ValueError, match="cannot be negative"):
        reconcile_day(
            database, on="2026-03-02", method="cash", statement_cents=0, tolerance_cents=-1
        )


def test_every_route_is_listed_even_with_no_statement_line(database: Database) -> None:
    _payment(database, suffix="a", on="2026-03-10", cents=1_500, method="cash")
    result = reconcile_all(database, on="2026-03-10")
    assert result["compared"] == 0
    assert result["matches"] is True
    assert result["recorded_cents"] == 1_500
    cash = next(row for row in result["items"] if row["method"] == "cash")
    assert cash["statement_cents"] is None
    assert cash["matches"] is None


def test_a_given_line_is_compared_and_a_gap_fails_the_day(database: Database) -> None:
    _payment(database, suffix="b", on="2026-03-10", cents=2_000, method="bank_transfer")
    good = reconcile_all(
        database, on="2026-03-10", statement={"bank_transfer": 2_000}, tolerance_cents=0
    )
    assert good["matches"] is True
    bad = reconcile_all(database, on="2026-03-10", statement={"bank_transfer": 1_800})
    assert bad["matches"] is False
    assert bad["difference_cents"] == -200


def test_a_route_the_ledger_does_not_know_is_refused(database: Database) -> None:
    with pytest.raises(ValueError, match="unknown payment method"):
        reconcile_all(database, on="2026-03-10", statement={"carrier_pigeon": 100})
