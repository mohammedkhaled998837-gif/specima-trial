"""Stopped accounts: who is on hold, what they owe, and since when.

The rules worth testing are that an active account is not listed, that the stop date comes from the
status audit entry, and that only open invoices count as owed.
"""

from __future__ import annotations

from lab_setup import START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.stopped_clients import stopped_clients

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _invoice(
    database: Database, client_id: str, *, suffix: str, total: int, paid: int, status: str
) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-10-01', '2026-10-31', ?, '2026-10-02', '2026-11-01',
                  ?, 0, 0, ?, ?, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            client_id,
            status,
            total,
            total,
            paid,
            NOW,
            NOW,
        ),
    )


def test_a_stopped_account_carries_what_it_owes(database: Database) -> None:
    repository = ClientRepository(database)
    created = repository.create(actor="nour", code="HOLD-1", name="Held Ltd")
    repository.set_status(actor="nour", client_id=created.id, status="on_hold")
    _invoice(database, created.id, suffix="a", total=50_000, paid=20_000, status="part_paid")
    _invoice(database, created.id, suffix="b", total=90_000, paid=90_000, status="paid")
    rows = stopped_clients(database)
    assert [
        (row["client"], row["status"], row["owed_cents"], row["open_invoices"]) for row in rows
    ] == [("HOLD-1", "on_hold", 30_000, 1)]
    assert rows[0]["stopped_on"] == NOW[:10]


def test_an_active_account_is_not_listed(database: Database) -> None:
    ClientRepository(database).create(actor="nour", code="ACTIVE-1", name="Active Ltd")
    assert [row["client"] for row in stopped_clients(database)] == []


def test_an_account_stopped_before_the_audit_has_no_date(database: Database) -> None:
    created = ClientRepository(database).create(actor="nour", code="OLD-1", name="Old Ltd")
    database.execute("UPDATE clients SET status = 'closed' WHERE id = ?", (created.id,))
    row = next(item for item in stopped_clients(database) if item["client"] == "OLD-1")
    assert row["stopped_on"] == ""
