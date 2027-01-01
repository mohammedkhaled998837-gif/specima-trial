"""The per-test view of the unbilled work.

The rules worth testing are that a test on an invoice line is not listed, that the list is ordered
by release so the run can be worked from the top, and that a test carries its price.
"""

from __future__ import annotations

from billing_setup import seed_release
from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.unbilled import unbilled_tests

NOW = format_instant(START)
HOLD = "2027-06-30T08:00:00Z"  # far after every report day: it must not matter
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _test(database: Database, *, suffix: str, released: str, price: int) -> str:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-10-01', '2026-10-01', 1, 'released', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-10-01T09:00:00Z', ?, ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, HOLD, price),
    )
    seed_release(database, test, on=released[:10])
    return test


def test_the_list_is_oldest_release_first(database: Database) -> None:
    _test(database, suffix="a", released="2026-10-20", price=2_000)
    _test(database, suffix="b", released="2026-10-05", price=3_000)
    rows = unbilled_tests(database, at=AT)
    assert [(row["released_on"], row["price_cents"], row["days"]) for row in rows] == [
        ("2026-10-05", 3_000, 26),
        ("2026-10-20", 2_000, 11),
    ]


def test_a_billed_test_is_not_listed(database: Database) -> None:
    test = _test(database, suffix="c", released="2026-10-05", price=3_000)
    invoice = new_id("inv", clock=CLOCK)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-X', ?, '2026-10-01', '2026-10-31', 'issued', '2026-10-31', '2026-11-30',
                  3000, 0, 0, 3000, 0, ?, ?)
        """,
        (invoice, CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, quantity, unit_price_cents,
            amount_cents, sample_test_id
        ) VALUES (?, ?, 1, 'test', 'run', 1, 3000, 3000, ?)
        """,
        (new_id("aud", clock=CLOCK), invoice, test),
    )
    assert unbilled_tests(database, at=AT) == []
