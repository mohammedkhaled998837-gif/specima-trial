"""The revenue mix: which methods and which kinds of line earned the money.

The rules worth testing are that a draft or voided invoice is not revenue, that a line is counted
under the method of the test it names, and that a share is a share of the whole window.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.revenue_mix import revenue_by_kind, revenue_by_method

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _line_id(suffix: str, position: int) -> str:
    """An invoice line id that differs per line, which is what the primary key needs."""
    seed = suffix + str(position)
    return new_id("pli", clock=CLOCK, random_source=lambda _n: (seed.encode() * 10)[:10])


def _billed(
    database: Database,
    *,
    suffix: str,
    issued: str,
    status: str = "issued",
    test_cents: int = 1_000,
    rush_cents: int = 0,
) -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', ?, ?, 1, 'released', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, issued, issued, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', ?, ?, ?, ?)
        """,
        (test, sample, METHOD_ANALYTE, issued, issued, test_cents, 1 if rush_cents else 0),
    )
    invoice = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    total = test_cents + rush_cents
    tax = total // 10
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1000, ?, ?, 0, ?, ?)
        """,
        (
            invoice,
            f"INV-{suffix}",
            CLIENT,
            issued,
            issued,
            status,
            issued,
            issued,
            total,
            tax,
            total + tax,
            NOW,
            NOW,
        ),
    )
    lines = [(1, "test", "Nitrate", 1, test_cents)]
    if rush_cents:
        lines.append((2, "rush", "Rush surcharge", 1, rush_cents))
    for position, kind, description, quantity, amount in lines:
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, sample_test_id,
                quantity, unit_price_cents, amount_cents
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _line_id(suffix, position),
                invoice,
                position,
                kind,
                description,
                test,
                quantity,
                amount,
                amount,
            ),
        )


def test_a_method_carries_what_its_tests_were_billed(database: Database) -> None:
    _billed(database, suffix="a", issued="2026-06-02", test_cents=1_000)
    _billed(database, suffix="b", issued="2026-06-03", test_cents=3_000)
    rows = revenue_by_method(database, since="2026-06-01T00:00:00Z", until="2026-06-30T23:59:59Z")
    assert [(row["lines"], row["tests"], row["amount_cents"], row["share_bp"]) for row in rows] == [
        (2, 2, 4_000, 10_000)
    ]


def test_a_rush_is_a_kind_and_not_a_method(database: Database) -> None:
    _billed(database, suffix="c", issued="2026-06-02", test_cents=1_000, rush_cents=500)
    methods = revenue_by_method(
        database, since="2026-06-01T00:00:00Z", until="2026-06-30T23:59:59Z"
    )
    kinds = revenue_by_kind(database, since="2026-06-01T00:00:00Z", until="2026-06-30T23:59:59Z")
    assert [row["amount_cents"] for row in methods] == [1_000]
    assert [(row["kind"], row["amount_cents"]) for row in kinds] == [("test", 1_000), ("rush", 500)]


def test_a_draft_is_not_revenue(database: Database) -> None:
    _billed(database, suffix="d", issued="2026-06-02", status="draft")
    since, until = "2026-06-01T00:00:00Z", "2026-06-30T23:59:59Z"
    assert revenue_by_method(database, since=since, until=until) == []
    assert revenue_by_kind(database, since=since, until=until) == []


def test_a_window_outside_the_issue_date_is_not_billed(database: Database) -> None:
    _billed(database, suffix="e", issued="2026-05-02")
    assert (
        revenue_by_method(database, since="2026-06-01T00:00:00Z", until="2026-06-30T23:59:59Z")
        == []
    )
