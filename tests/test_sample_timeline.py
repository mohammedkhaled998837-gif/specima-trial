"""Everything that happened to one sample, in the order it happened."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.errors import NotFoundError
from specima.store.db import Database
from specima.store.sample_timeline import sample_timeline


@pytest.fixture
def sample(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('smp-tl-1', 'S-TL1', ?, 'groundwater', '2026-03-14T06:00:00Z',
                '2026-03-14T09:00:00Z', 'resulted', '2026-03-14T09:00:00Z',
                '2026-03-15T09:00:00Z')
        """,
        (CLIENT,),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-tl-1', 'smp-tl-1', ?, 'resulted', '2026-03-14T09:30:00Z',
                '2026-03-17T09:30:00Z', 3300, 1)
        """,
        (METHOD_ANALYTE,),
    )
    database.execute(
        """
        INSERT INTO custody_events (id, sample_id, at, actor, action, counterparty, note)
        VALUES ('cst-tl-1', 'smp-tl-1', '2026-03-14T09:05:00Z', 'nour', 'received', 'driver', NULL)
        """
    )
    database.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status, verified_at, verified_by)
        VALUES ('res-tl-1', 'tst-tl-1', '12.4', 'none', 1, '2026-03-15T10:00:00Z', 'hala',
                'verified', '2026-03-15T11:00:00Z', 'omar')
        """
    )
    database.execute(
        """
        INSERT INTO hold_extensions (id, sample_test_id, requested_hours, reason, requested_at,
                                     requested_by, status)
        VALUES ('hex-tl-1', 'tst-tl-1', 24, 'instrument down', '2026-03-14T20:00:00Z', 'hala',
                'approved')
        """
    )
    return database


def test_the_events_come_back_in_the_order_they_happened(sample: Database) -> None:
    events = sample_timeline(sample, code="S-TL1")
    assert [event["kind"] for event in events] == [
        "collected",
        "registered",
        "received",
        "custody",
        "ordered",
        "hold",
        "entered",
        "verified",
    ]
    assert events[0]["at"] < events[-1]["at"]


def test_each_event_says_what_happened_and_who_did_it(sample: Database) -> None:
    events = sample_timeline(sample, code="S-TL1")
    by_kind = {event["kind"]: event for event in events}
    assert by_kind["custody"]["actor"] == "nour"
    assert by_kind["entered"]["detail"] == "12.4"
    assert by_kind["verified"]["actor"] == "omar"
    assert "rush" in by_kind["ordered"]["what"]
    assert by_kind["hold"]["detail"] == "instrument down"


def test_a_billed_test_shows_the_invoice(sample: Database) -> None:
    sample.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-tl-1', 'INV-TL-1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                '2026-04-19', 3300, 1400, 462, 3762, 0, '2026-03-20T08:00:00Z',
                '2026-03-20T08:00:00Z')
        """,
        (CLIENT,),
    )
    sample.execute(
        """
        INSERT INTO invoice_lines (id, invoice_id, position, kind, description, sample_test_id,
                                  quantity, unit_price_cents, amount_cents)
        VALUES ('inl-tl-1', 'inv-tl-1', 1, 'test', 'S-TL1', 'tst-tl-1', 1, 3300, 3300)
        """
    )
    events = sample_timeline(sample, code="S-TL1")
    last = events[-1]
    assert last["kind"] == "invoiced"
    assert last["what"] == "INV-TL-1"
    assert "3300 cents" in last["detail"]


def test_an_unknown_code_is_refused(sample: Database) -> None:
    with pytest.raises(NotFoundError):
        sample_timeline(sample, code="S-NOPE")
