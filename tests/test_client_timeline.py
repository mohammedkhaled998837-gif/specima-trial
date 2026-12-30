"""One account's whole relationship with the laboratory, in the order it happened."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, START
from specima.clock import format_instant
from specima.errors import NotFoundError
from specima.store.client_timeline import client_timeline
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def account(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO quotes (id, number, client_id, status, issue_date, valid_until, net_cents,
                            tax_rate_bp, tax_cents, total_cents, created_at, updated_at)
        VALUES ('quo-ctl-1', 'Q-CTL-1', ?, 'accepted', '2026-03-01', '2026-03-31', 10000, 1400,
                1400, 11400, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-ctl-1', 'INV-CTL-1', ?, '2026-03-01', '2026-03-31', 'issued', '2026-03-20',
                '2026-04-19', 5000, 1400, 700, 5700, 0, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES ('pay-ctl-1', 'R-CTL-1', ?, '2026-03-25', 5700, 'bank_transfer', 'received', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO credit_notes (id, number, invoice_id, reason, amount_cents, issued_on,
                                  created_at)
        VALUES ('cre-ctl-1', 'CN-CTL-1', 'inv-ctl-1', 'late delivery', 700, '2026-03-22', ?)
        """,
        (NOW,),
    )
    return database


def test_the_relationship_comes_back_in_order(account: Database) -> None:
    code = account.query_one("SELECT code FROM clients WHERE id = ?", (CLIENT,))
    assert code is not None
    events = client_timeline(account, code=str(code["code"]))
    kinds = [event["kind"] for event in events]
    assert kinds[0] == "opened"
    assert "quote" in kinds
    assert "invoice" in kinds
    assert "credit" in kinds
    assert "payment" in kinds
    assert events[-1]["kind"] == "payment"


def test_each_event_carries_what_it_was_worth(account: Database) -> None:
    code = account.query_one("SELECT code FROM clients WHERE id = ?", (CLIENT,))
    assert code is not None
    events = client_timeline(account, code=str(code["code"]))
    by_kind = {event["kind"]: event for event in events}
    assert by_kind["quote"]["what"] == "quote Q-CTL-1 accepted"
    assert "11400 cents" in by_kind["quote"]["detail"]
    assert "5700 cents by bank_transfer" in by_kind["payment"]["detail"]
    assert "late delivery" in by_kind["credit"]["detail"]


def test_an_account_with_nothing_but_its_opening_reads_as_one_row(database: Database) -> None:
    code = database.query_one("SELECT code FROM clients WHERE id = ?", (CLIENT,))
    assert code is not None
    events = client_timeline(database, code=str(code["code"]))
    assert [event["kind"] for event in events] == ["opened"]


def test_an_unknown_code_is_refused(account: Database) -> None:
    with pytest.raises(NotFoundError):
        client_timeline(account, code="NOPE")
