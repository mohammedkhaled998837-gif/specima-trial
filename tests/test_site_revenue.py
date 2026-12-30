"""What each monitoring site was billed, year by year.

Three rules carry the report: a line is attributed to the site the sample came from, a line with no
sample behind it belongs to the client rather than a site, and only invoices the office raised
count.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.site_revenue import site_revenue

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _site(database: Database, *, suffix: str) -> str:
    ident = new_id("sit", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sites (id, client_id, code, name, matrix, created_at)
        VALUES (?, ?, ?, 'Borehole 1', 'groundwater', ?)
        """,
        (ident, CLIENT, f"SITE-{suffix}", NOW),
    )
    return ident


def _billed_sample(database: Database, *, suffix: str, site_id: str, amount: int) -> str:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, site_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 'groundwater', '2026-02-01T08:00:00Z', 'released', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, site_id, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-02-01T08:00:00Z', '2026-02-10T08:00:00Z', ?, 0)
        """,
        (test, sample, METHOD_ANALYTE, amount),
    )
    invoice = f"inv-{suffix}"
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-20', '2026-03-22',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (invoice, f"INV-{suffix}", CLIENT, amount, amount, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id, quantity,
            unit_price_cents, amount_cents
        ) VALUES (?, ?, 1, 'test', 'Nitrate', ?, 1, ?, ?)
        """,
        (f"inl-{suffix}", invoice, test, amount, amount),
    )
    return sample


def test_the_site_carries_what_its_samples_were_billed(database: Database) -> None:
    site = _site(database, suffix="a")
    _billed_sample(database, suffix="1", site_id=site, amount=4_000)
    _billed_sample(database, suffix="2", site_id=site, amount=6_000)
    rows = site_revenue(database, since="2026-02-01", until="2026-02-28")
    assert [(row["site"], row["samples"], row["billed_cents"]) for row in rows] == [
        ("SITE-a", 2, 10_000)
    ]


def test_a_line_without_a_sample_is_not_a_site_line(database: Database) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES ('inv-free', 'INV-FREE', ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-20',
                  '2026-03-22', 5000, 0, 0, 5000, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, quantity, unit_price_cents, amount_cents
        ) VALUES ('inl-free', 'inv-free', 1, 'surcharge', 'Callout', 1, 5000, 5000)
        """
    )
    assert site_revenue(database, since="2026-02-01", until="2026-02-28") == []


def test_a_window_without_invoices_says_nothing(database: Database) -> None:
    site = _site(database, suffix="b")
    _billed_sample(database, suffix="3", site_id=site, amount=4_000)
    assert site_revenue(database, since="2026-08-01", until="2026-08-31") == []
