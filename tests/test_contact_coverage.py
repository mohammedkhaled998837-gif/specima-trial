"""Contact coverage: which accounts nobody can ring.

The rules worth testing are that an account with no contacts comes first, that a contact with
neither a phone nor an email does not count as reachable, and that a draft invoice is not counted
as money the account brought in.
"""

from __future__ import annotations

from lab_setup import START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.client_contacts import ClientContactRepository
from specima.store.clients import ClientRepository
from specima.store.contact_coverage import contact_coverage
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _client(database: Database, code: str, name: str) -> str:
    created = ClientRepository(database).create(actor="nour", code=code, name=name)
    return created.id


def _invoice(database: Database, client_id: str, suffix: str, total: int, status: str) -> None:
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-10-01', '2026-10-31', ?, '2026-10-02', '2026-11-01',
                  ?, 0, 0, ?, 0, ?, ?)
        """,
        (
            new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"INV-{suffix}",
            client_id,
            status,
            total,
            total,
            NOW,
            NOW,
        ),
    )


def test_an_account_with_no_contacts_comes_first(database: Database) -> None:
    bare = _client(database, "BARE-1", "Bare Ltd")
    covered = _client(database, "COV-1", "Covered Ltd")
    _invoice(database, bare, "a", 500_000, "issued")
    _invoice(database, covered, "b", 100_000, "issued")
    ClientContactRepository(database).add(actor="nour", code="COV-1", name="Hana", phone="555")
    rows = [row for row in contact_coverage(database) if row["client"] in {"BARE-1", "COV-1"}]
    assert [(row["client"], row["contacts"]) for row in rows] == [("BARE-1", 0), ("COV-1", 1)]


def test_a_contact_without_a_phone_or_email_is_not_reachable(database: Database) -> None:
    _client(database, "NAMED-1", "Named Ltd")
    ClientContactRepository(database).add(actor="nour", code="NAMED-1", name="Hana")
    row = next(row for row in contact_coverage(database) if row["client"] == "NAMED-1")
    assert (row["contacts"], row["reachable"], row["first_call"]) == (1, 0, "Hana")


def test_a_draft_invoice_is_not_counted(database: Database) -> None:
    client_id = _client(database, "DRAFT-1", "Draft Ltd")
    _invoice(database, client_id, "c", 900_000, "draft")
    row = next(row for row in contact_coverage(database) if row["client"] == "DRAFT-1")
    assert row["invoiced_cents"] == 0
