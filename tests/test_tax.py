"""The tax return counts documents by their own date, and a credit reverses both parts.

What is worth testing here is the split: a credit note carries a gross amount, and the
tax it reverses has to come back out of it exactly, or the return adds up to a figure
the invoices do not support.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.tax import vat_return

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
    suffix: str,
    issue_date: str,
    net_cents: int,
    rate_bp: int,
    status: str = "issued",
) -> str:
    tax_cents = net_cents * rate_bp // 10000
    invoice_id = f"inv_tax_{suffix}"
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-03-01', '2026-03-31', ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            invoice_id,
            f"INV-{suffix}",
            CLIENT,
            status,
            issue_date,
            issue_date,
            net_cents,
            rate_bp,
            tax_cents,
            net_cents + tax_cents,
            format_instant(START),
            format_instant(START),
        ),
    )
    return invoice_id


def _credit(
    database: Database, *, invoice_id: str, suffix: str, amount_cents: int, issued_on: str
) -> None:
    database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, reason, amount_cents, issued_on, created_at
        ) VALUES (?, ?, ?, 'goodwill', ?, ?, ?)
        """,
        (
            f"crn_tax_{suffix}",
            f"CRN-{suffix}",
            invoice_id,
            amount_cents,
            issued_on,
            format_instant(START),
        ),
    )


def test_the_return_groups_the_tax_by_rate(database: Database) -> None:
    _invoice(database, suffix="A", issue_date="2026-04-02", net_cents=10000, rate_bp=1400)
    _invoice(database, suffix="B", issue_date="2026-04-03", net_cents=20000, rate_bp=1400)
    _invoice(database, suffix="C", issue_date="2026-04-04", net_cents=5000, rate_bp=0)
    payload = vat_return(database, since="2026-04-01", until="2026-04-30")
    rates = {row["tax_rate_bp"]: row for row in payload["rates"]}
    assert sorted(rates) == [0, 1400]
    assert rates[1400]["invoices"] == 2
    assert rates[1400]["net_cents"] == 30000
    assert rates[1400]["tax_cents"] == 4200
    assert rates[0]["tax_cents"] == 0
    assert payload["totals"]["net_cents"] == 35000
    assert payload["totals"]["tax_cents"] == 4200
    assert payload["from"] == "2026-04-01"
    assert payload["to"] == "2026-04-30"


def test_a_draft_and_a_void_invoice_are_not_in_the_return(database: Database) -> None:
    _invoice(
        database, suffix="D", issue_date="2026-04-02", net_cents=10000, rate_bp=1400, status="draft"
    )
    _invoice(
        database, suffix="V", issue_date="2026-04-03", net_cents=10000, rate_bp=1400, status="void"
    )
    payload = vat_return(database, since="2026-04-01", until="2026-04-30")
    assert payload["rates"] == []
    assert payload["totals"]["tax_cents"] == 0


def test_a_credit_note_reverses_the_tax_the_invoice_added(database: Database) -> None:
    invoice_id = _invoice(
        database, suffix="A", issue_date="2026-03-20", net_cents=10000, rate_bp=1400
    )
    _credit(database, invoice_id=invoice_id, suffix="1", amount_cents=1140, issued_on="2026-04-05")
    payload = vat_return(database, since="2026-04-01", until="2026-04-30")
    assert len(payload["rates"]) == 1
    row = payload["rates"][0]
    assert row["tax_rate_bp"] == 1400
    assert row["invoices"] == 0
    assert row["credits"] == 1
    assert row["credited_cents"] == 1140
    assert row["credited_net_cents"] == 1000
    assert row["credited_tax_cents"] == 140
    assert row["net_after_credits_cents"] == -1000
    assert row["tax_after_credits_cents"] == -140
    assert payload["totals"]["tax_after_credits_cents"] == -140


def test_the_period_includes_its_last_day(database: Database) -> None:
    _invoice(database, suffix="L", issue_date="2026-04-30", net_cents=1000, rate_bp=1400)
    payload = vat_return(database, since="2026-04-01", until="2026-04-30")
    assert payload["totals"]["invoices"] == 1


def test_a_period_that_ends_before_it_starts_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        vat_return(database, since="2026-04-30", until="2026-04-01")
