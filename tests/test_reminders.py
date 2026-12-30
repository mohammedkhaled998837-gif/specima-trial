"""A reminder is a record of an action, and the rules that keep it honest.

Two refusals matter: a reminder cannot be dated in the future, and it cannot be
recorded against an invoice that owes nothing. Without the first the chase list shows
a call that has not happened; without the second it shows a call that never needed to.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError, NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.reminders import chase_list, record_reminder, reminders_for

START = datetime(2026, 4, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    now = format_instant(START)
    handle.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (CLIENT, now, now),
    )
    yield handle
    handle.close()


def _invoice(
    database: Database,
    *,
    suffix: str = "A",
    status: str = "issued",
    total_cents: int = 10000,
    paid_cents: int = 0,
    credited_cents: int = 0,
) -> str:
    invoice_id = f"inv_reminder_{suffix}"
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', ?, '2026-03-31', '2026-04-30',
                  ?, 0, 0, ?, ?, ?, ?)
        """,
        (
            invoice_id,
            f"INV-{suffix}",
            CLIENT,
            status,
            total_cents,
            total_cents,
            paid_cents,
            now,
            now,
        ),
    )
    if credited_cents:
        database.execute(
            """
            UPDATE invoices SET credited_cents = ? WHERE id = ?
            """,
            (credited_cents, invoice_id),
        )
    return invoice_id


def test_a_reminder_is_recorded_and_read_back(database: Database) -> None:
    invoice_id = _invoice(database)
    reminder_id = record_reminder(
        database,
        actor="nour",
        invoice_id=invoice_id,
        sent_on="2026-04-29",
        channel="email",
        note="second request",
    )
    assert reminder_id.startswith("rmd_")
    rows = reminders_for(database, invoice_id=invoice_id)
    assert len(rows) == 1
    assert rows[0]["sent_on"] == "2026-04-29"
    assert rows[0]["channel"] == "email"
    assert rows[0]["note"] == "second request"


def test_a_reminder_cannot_be_dated_in_the_future(database: Database) -> None:
    invoice_id = _invoice(database)
    with pytest.raises(InputError, match="cannot be sent in the future"):
        record_reminder(
            database, actor="nour", invoice_id=invoice_id, sent_on="2026-05-02", channel="phone"
        )


def test_a_reminder_on_a_settled_invoice_is_refused(database: Database) -> None:
    invoice_id = _invoice(database, status="paid", paid_cents=10000)
    with pytest.raises(RuleViolation, match="owes nothing"):
        record_reminder(
            database, actor="nour", invoice_id=invoice_id, sent_on="2026-04-29", channel="email"
        )


def test_a_reminder_on_a_draft_or_void_invoice_is_refused(database: Database) -> None:
    for suffix, status in (("D", "draft"), ("V", "void")):
        invoice_id = _invoice(database, suffix=suffix, status=status)
        with pytest.raises(RuleViolation, match="only an issued invoice"):
            record_reminder(
                database, actor="nour", invoice_id=invoice_id, sent_on="2026-04-29", channel="email"
            )


def test_an_unknown_channel_is_refused(database: Database) -> None:
    invoice_id = _invoice(database)
    with pytest.raises(RuleViolation, match="unknown reminder channel"):
        record_reminder(
            database,
            actor="nour",
            invoice_id=invoice_id,
            sent_on="2026-04-29",
            channel="carrier_pigeon",
        )


def test_an_unknown_invoice_is_a_not_found_error(database: Database) -> None:
    with pytest.raises(NotFoundError):
        record_reminder(
            database, actor="nour", invoice_id="inv_none", sent_on="2026-04-29", channel="email"
        )


def test_the_reminder_is_audited(database: Database) -> None:
    invoice_id = _invoice(database)
    record_reminder(
        database, actor="nour", invoice_id=invoice_id, sent_on="2026-04-29", channel="letter"
    )
    entry = database.query_one(
        "SELECT action, actor, after_json FROM audit_entries WHERE action = 'invoice.remind'"
    )
    assert entry is not None
    assert entry["actor"] == "nour"
    assert "2026-04-29" in str(entry["after_json"])


def test_the_chase_list_puts_the_oldest_debt_first(database: Database) -> None:
    """The sheet a credit controller works from: what is owed, and when we last asked."""
    old = _invoice(database, suffix="OLD")
    new = _invoice(database, suffix="NEW")
    database.execute("UPDATE invoices SET due_date = '2026-04-01' WHERE id = ?", (old,))
    database.execute("UPDATE invoices SET due_date = '2026-04-20' WHERE id = ?", (new,))
    record_reminder(database, actor="nour", invoice_id=old, sent_on="2026-04-25", channel="email")
    record_reminder(database, actor="nour", invoice_id=old, sent_on="2026-04-28", channel="phone")
    rows = chase_list(database, at="2026-04-30")
    assert [row["invoice"] for row in rows] == ["INV-OLD", "INV-NEW"]
    assert rows[0]["days_overdue"] == 29
    assert rows[0]["reminders"] == 2
    assert rows[0]["last_reminder_on"] == "2026-04-28"
    assert rows[1]["reminders"] == 0
    assert rows[1]["last_reminder_on"] is None
    assert all(row["outstanding_cents"] == 10000 for row in rows)


def test_the_chase_list_leaves_out_what_is_not_late_or_not_owed(database: Database) -> None:
    late = _invoice(database, suffix="LATE")
    database.execute("UPDATE invoices SET due_date = '2026-04-01' WHERE id = ?", (late,))
    paid = _invoice(database, suffix="PAID", status="paid", paid_cents=10000)
    database.execute("UPDATE invoices SET due_date = '2026-04-01' WHERE id = ?", (paid,))
    fresh = _invoice(database, suffix="FRESH")
    database.execute("UPDATE invoices SET due_date = '2026-06-01' WHERE id = ?", (fresh,))
    rows = chase_list(database, at="2026-04-30")
    assert [row["invoice"] for row in rows] == ["INV-LATE"]


def test_the_chase_list_narrows_to_one_client(database: Database) -> None:
    mine = _invoice(database, suffix="MINE")
    database.execute("UPDATE invoices SET due_date = '2026-04-01' WHERE id = ?", (mine,))
    rows = chase_list(database, at="2026-04-30", client_id=CLIENT)
    assert [row["invoice"] for row in rows] == ["INV-MINE"]
    assert chase_list(database, at="2026-04-30", client_id="clt_none") == []
