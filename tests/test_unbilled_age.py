"""How long the unbilled money has been waiting.

Three rules carry the report: only released work no invoice claims is counted, the age comes from
the release rather than the hold date, and the bands of a report add up to the whole
unbilled pile.
"""

from __future__ import annotations

from billing_setup import seed_release
from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.unbilled_age import unbilled_age

NOW = format_instant(START)
HOLD = "2027-06-30T08:00:00Z"  # far after every report day: it must not matter
CLOCK = FixedClock(START)


def _released(database: Database, *, suffix: str, released: str, price: int) -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', ?, 'released', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, released, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', ?, ?, ?, 0)
        """,
        (f"tst-{suffix}", sample, METHOD_ANALYTE, released, HOLD, price),
    )
    seed_release(database, f"tst-{suffix}", on=released[:10])


def test_each_age_band_carries_its_own_money(database: Database) -> None:
    _released(database, suffix="a", released="2026-03-10T08:00:00Z", price=1_000)
    _released(database, suffix="b", released="2026-02-10T08:00:00Z", price=3_000)
    rows = unbilled_age(database, at="2026-03-14")
    assert [(row["band"], row["tests"], row["value_cents"]) for row in rows] == [
        ("0-30 days", 1, 1_000),
        ("31-60 days", 1, 3_000),
    ]
    assert sum(row["share_bp"] for row in rows) == 10_000


def test_a_billed_test_is_not_counted(database: Database) -> None:
    _released(database, suffix="c", released="2026-02-10T08:00:00Z", price=2_000)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-ua-1', 'INV-UA1', ?, '2026-02-01', '2026-02-28', 'issued', '2026-03-01',
                  '2026-04-01', 2000, 0, 0, 2000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES ('inl-ua-1', 'inv-ua-1', 1, 'test', 'Nitrate',
                  (SELECT id FROM sample_tests WHERE id = 'tst-c'), 1, 2000, 2000)
        """
    )
    assert unbilled_age(database, at="2026-03-14") == []


def test_work_released_after_the_report_day_is_not_counted(database: Database) -> None:
    _released(database, suffix="d", released="2026-04-10T08:00:00Z", price=1_000)
    assert unbilled_age(database, at="2026-03-14") == []
