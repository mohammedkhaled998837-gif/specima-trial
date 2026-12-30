"""Who changed the money, and when.

The audit log is the only place the question has one answer for invoices, payments,
credits and refunds together, so the tests that matter are that it reads all of them, that
it carries an amount only where the entry has one, and that the window and the actor
narrow it.
"""

from __future__ import annotations

import pytest

import lab_setup
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.audit_report import money_changes
from specima.store.db import Database

CLOCK = FixedClock(lab_setup.START)
NOW = format_instant(lab_setup.START)


def _entry(
    database: Database,
    *,
    suffix: str,
    at: str,
    action: str,
    actor: str = "nour",
    after: str | None = None,
    before: str | None = None,
) -> None:
    database.execute(
        """
        INSERT INTO audit_entries (
            id, at, actor, action, entity_type, entity_id, before_json, after_json
        ) VALUES (?, ?, ?, ?, 'invoice', 'inv_1', ?, ?)
        """,
        (
            new_id("aud", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            at,
            actor,
            action,
            before,
            after,
        ),
    )


def test_a_payment_and_a_write_off_both_carry_their_amount(database: Database) -> None:
    _entry(
        database,
        suffix="a",
        at="2026-03-02T09:00:00+00:00",
        action="payment.record",
        after='{"amount_cents": 5000}',
    )
    _entry(
        database,
        suffix="b",
        at="2026-03-03T09:00:00+00:00",
        action="invoice.write_off",
        before='{"outstanding_cents": 2000, "status": "issued"}',
    )
    rows = money_changes(database, since="2026-03-01", until="2026-03-31")
    assert [row["amount_cents"] for row in rows] == [5_000, 2_000]
    assert [row["action"] for row in rows] == ["payment.record", "invoice.write_off"]


def test_an_action_with_no_single_amount_shows_none(database: Database) -> None:
    _entry(database, suffix="c", at="2026-03-04T09:00:00+00:00", action="invoice.issue")
    rows = money_changes(database, since="2026-03-01", until="2026-03-31")
    assert rows[0]["amount_cents"] is None


def test_an_action_outside_the_money_list_is_left_out(database: Database) -> None:
    _entry(database, suffix="d", at="2026-03-05T09:00:00+00:00", action="client.update")
    assert money_changes(database, since="2026-03-01", until="2026-03-31") == []


def test_the_actor_and_the_window_narrow_it(database: Database) -> None:
    _entry(
        database,
        suffix="e",
        at="2026-03-06T09:00:00+00:00",
        action="payment.refund",
        actor="hala",
        after='{"amount_cents": 700}',
    )
    _entry(
        database,
        suffix="f",
        at="2026-04-06T09:00:00+00:00",
        action="payment.refund",
        actor="nour",
        after='{"amount_cents": 900}',
    )
    assert len(money_changes(database, since="2026-03-01", until="2026-03-31")) == 1
    only_hala = money_changes(database, since="2026-03-01", until="2026-04-30", actor="hala")
    assert [row["amount_cents"] for row in only_hala] == [700]


def test_a_reversed_window_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        money_changes(database, since="2026-03-31", until="2026-03-01")
