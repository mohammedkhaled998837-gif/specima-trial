"""Narrowing the money reports to one account.

The aging buckets and the receivables list are the two reports a credit controller narrows to
one client on a call, so the tests that matter are that the narrowing keeps one account, that an
account with nothing owed is an empty list rather than an error, and that an unknown code is a
refusal.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import NotFoundError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.money_reports import aging, receivables

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _client(database: Database, *, code: str) -> str:
    ident = new_id("clt", clock=CLOCK, random_source=lambda _: (code.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, ?, ?, 0, 30, ?, ?)
        """,
        (ident, code, f"{code} Water", NOW, NOW),
    )
    return ident


def _invoice(database: Database, *, client_id: str, suffix: str, total: int, due: str) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-02-01', '2026-02-28', 'issued', '2026-02-28', ?,
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            client_id,
            due,
            total,
            total,
            NOW,
            NOW,
        ),
    )


def test_aging_keeps_one_account(database: Database) -> None:
    other = _client(database, code="OT-1")
    _invoice(database, client_id=lab_setup.CLIENT, suffix="1", total=4000, due="2026-03-01")
    _invoice(database, client_id=other, suffix="2", total=9000, due="2026-03-01")
    assert aging(database, at="2026-03-14")[1]["outstanding_cents"] == 13_000
    assert aging(database, at="2026-03-14", client_code="nw-1")[1]["outstanding_cents"] == 4_000


def test_receivables_keeps_one_account(database: Database) -> None:
    other = _client(database, code="OT-1")
    _invoice(database, client_id=lab_setup.CLIENT, suffix="3", total=4000, due="2026-03-01")
    _invoice(database, client_id=other, suffix="4", total=9000, due="2026-03-01")
    assert len(receivables(database, at="2026-03-14")) == 2
    narrowed = receivables(database, at="2026-03-14", client_code="OT-1")
    assert [row["client"] for row in narrowed] == ["OT-1"]


def test_an_account_that_owes_nothing_is_an_empty_list(database: Database) -> None:
    _client(database, code="EM-1")
    assert receivables(database, at="2026-03-14", client_code="EM-1") == []


def test_an_unknown_account_is_a_refusal(database: Database) -> None:
    with pytest.raises(NotFoundError, match="no such client"):
        aging(database, at="2026-03-14", client_code="ZZ-9")
