"""Finished work nobody has billed, grouped by method.

Three rules carry the report: only a released test on no invoice line is counted, the work is
grouped by the method that produced it rather than by the client, and the age is counted from the
release whatever the hold date says.
"""

from __future__ import annotations

from billing_setup import seed_release
from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.unbilled_method import unbilled_by_method

NOW = format_instant(START)
HOLD = "2027-06-30T08:00:00Z"  # far after every report day: it must not matter
CLOCK = FixedClock(START)


def _released_test(database: Database, *, suffix: str, released: str, price: int = 3_000) -> str:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', ?, 'released', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, released, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', ?, ?, ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, released, HOLD, price),
    )
    seed_release(database, test, on=released[:10])
    return test


def test_the_unbilled_work_is_grouped_by_method(database: Database) -> None:
    _released_test(database, suffix="a", released="2026-02-10T08:00:00Z")
    _released_test(database, suffix="b", released="2026-02-12T08:00:00Z")
    rows = unbilled_by_method(database, at="2026-03-14")
    assert [(row["method"], row["tests"], row["value_cents"]) for row in rows] == [
        ("IC-NO3", 2, 6_000)
    ]
    assert rows[0]["oldest_days"] == 32


def test_a_billed_test_is_not_counted(database: Database) -> None:
    test = _released_test(database, suffix="c", released="2026-02-10T08:00:00Z")
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-um-1', 'INV-UM1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-03-01',
                  '2026-04-01', 3000, 0, 0, 3000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-um-1', 'inv-um-1', 1, 'test', 'Nitrate', ?, 1, 3000, 3000)
        """,
        (test,),
    )
    assert unbilled_by_method(database, at="2026-03-14") == []


def test_work_released_after_the_report_day_is_not_listed(database: Database) -> None:
    _released_test(database, suffix="d", released="2026-04-10T08:00:00Z")
    assert unbilled_by_method(database, at="2026-03-14") == []
