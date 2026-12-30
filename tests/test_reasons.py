"""Reasons recorded at the time: why an invoice was voided and why a test was cancelled.

The rules worth testing are that the reason comes from the audit entry, that a change recorded
without one shows as `unsaid` rather than disappearing, and that the shares of a month add up.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.reasons import cancel_reasons, void_reasons

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(database: Database, *, suffix: str, total: int) -> str:
    invoice_id = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-10-01', '2026-10-31', 'void', '2026-10-02', '2026-11-01',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (invoice_id, f"INV-{suffix}", CLIENT, total, total, NOW, NOW),
    )
    return invoice_id


def _audit(database: Database, *, action: str, entity_id: str, reason: str | None) -> None:
    database.execute(
        """
        INSERT INTO audit_entries (id, at, actor, action, entity_type, entity_id, before_json,
                                   after_json)
        VALUES (?, '2026-10-10T09:00:00Z', 'nour', ?, 'invoice', ?, NULL, ?)
        """,
        (
            new_id("aud", clock=CLOCK),
            action,
            entity_id,
            None if reason is None else f'{{"status": "void", "reason": "{reason}"}}',
        ),
    )


def test_the_reason_comes_from_the_audit_entry(database: Database) -> None:
    first = _invoice(database, suffix="a", total=100_000)
    second = _invoice(database, suffix="b", total=300_000)
    _audit(database, action="invoice.void", entity_id=first, reason="wrong client")
    _audit(database, action="invoice.void", entity_id=second, reason="wrong client")
    rows = void_reasons(database, since="2026-10-01", until="2026-10-31")
    assert rows == [
        {
            "month": "2026-10",
            "reason": "wrong client",
            "invoices": 2,
            "voided_cents": 400_000,
            "share_bp": 10_000,
        }
    ]


def test_a_void_without_a_reason_is_unsaid(database: Database) -> None:
    voided = _invoice(database, suffix="c", total=50_000)
    _audit(database, action="invoice.void", entity_id=voided, reason=None)
    rows = void_reasons(database, since="2026-10-01", until="2026-10-31")
    assert [(row["reason"], row["voided_cents"]) for row in rows] == [("unsaid", 50_000)]


def test_two_reasons_share_the_month(database: Database) -> None:
    first = _invoice(database, suffix="d", total=75_000)
    second = _invoice(database, suffix="e", total=25_000)
    _audit(database, action="invoice.void", entity_id=first, reason="duplicate")
    _audit(database, action="invoice.void", entity_id=second, reason="wrong client")
    rows = void_reasons(database, since="2026-10-01", until="2026-10-31")
    assert [(row["reason"], row["share_bp"]) for row in rows] == [
        ("duplicate", 7_500),
        ("wrong client", 2_500),
    ]


def test_a_cancelled_test_carries_its_reason_and_price(database: Database) -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: b"f" * 10)
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, 'S-1', ?, 'soil', '2026-10-01', '2026-10-01', 1, 'received', ?, ?)
        """,
        (sample, CLIENT, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: b"g" * 10)
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'cancelled', '2026-10-02T09:00:00Z', '2026-10-09', 4500, 0)
        """,
        (test, sample, METHOD_ANALYTE),
    )
    _audit(database, action="test.cancel", entity_id=test, reason="client withdrew")
    rows = cancel_reasons(database, since="2026-10-01", until="2026-10-31")
    assert [(row["reason"], row["tests"], row["cancelled_cents"]) for row in rows] == [
        ("client withdrew", 1, 4_500)
    ]
