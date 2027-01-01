"""Billing a whole period in one pass.

The pass exists so no account is missed, so the tests are about the three rules that keep
it honest: an account with nothing released is skipped, an account past its ceiling keeps a
draft without stopping the run, and a test already invoiced is never billed twice.
"""

from __future__ import annotations

import pytest

import lab_setup
from billing_setup import seed_release
from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.bulk_billing import bill_period, preview_period
from specima.store.clients import ClientRepository
from specima.store.db import Database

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


def _released_test(database: Database, *, client_id: str, code: str) -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (code.encode() * 10)[:10])
    test = new_id("tst", clock=CLOCK, random_source=lambda _: ((code + "t").encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (sample, code, client_id, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (test, sample, lab_setup.METHOD_ANALYTE),
    )
    seed_release(database, test)


def _seed_northline(database: Database) -> None:
    """One released test for the account every test starts with."""
    _released_test(database, client_id=lab_setup.CLIENT, code="NW-0001")


def _bill(database: Database, *, issue: bool = True) -> list[dict[str, object]]:
    database.clock = CLOCK.advance(days=17)
    return bill_period(
        BillingRepository(database),
        actor="nour",
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
        issue=issue,
    )


def test_the_account_with_released_work_is_billed_and_the_empty_one_skipped(
    database: Database,
) -> None:
    _client(database, code="EM-1")
    _seed_northline(database)
    rows = _bill(database)
    by_client = {str(row["client"]): row for row in rows}
    assert by_client["NW-1"]["status"] == "issued"
    assert by_client["NW-1"]["invoice"] == "INV-2026-00001"
    assert by_client["NW-1"]["total_cents"] == 2_500
    assert by_client["EM-1"]["status"] == "skipped"
    assert "nothing released" in str(by_client["EM-1"]["note"])


def test_draft_only_writes_the_invoice_without_issuing_it(database: Database) -> None:
    _seed_northline(database)
    rows = _bill(database, issue=False)
    assert rows[0]["status"] == "draft"
    assert (
        database.scalar("SELECT status FROM invoices WHERE client_id = ?", (lab_setup.CLIENT,))
        == "draft"
    )


def test_a_ceiling_leaves_a_draft_and_does_not_stop_the_run(database: Database) -> None:
    _seed_northline(database)
    other = _client(database, code="OK-1")
    _released_test(database, client_id=other, code="OK-0001")
    ClientRepository(database).set_credit_limit(actor="nour", code="NW-1", cents=0)
    rows = _bill(database)
    by_client = {str(row["client"]): row for row in rows}
    assert by_client["NW-1"]["status"] == "draft"
    assert "credit limit" in str(by_client["NW-1"]["note"])
    assert by_client["OK-1"]["status"] == "issued"


def test_the_preview_writes_nothing(database: Database) -> None:
    _seed_northline(database)
    rows = preview_period(
        BillingRepository(database),
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert rows[0]["status"] == "would issue"
    assert rows[0]["total_cents"] == 2_500
    assert rows[0]["lines"] == 1
    assert database.scalar("SELECT count(*) FROM invoices") == 0


def test_a_second_run_does_not_bill_the_same_test_twice(database: Database) -> None:
    _seed_northline(database)
    _bill(database)
    rows = _bill(database)
    assert rows[0]["status"] == "skipped"
    assert "nothing released" in str(rows[0]["note"])
    assert database.scalar("SELECT count(*) FROM invoices") == 1


def test_a_reversed_period_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end on or after"):
        bill_period(
            BillingRepository(database),
            actor="nour",
            period_start="2026-03-31",
            period_end="2026-03-01",
            issue_date="2026-03-31",
        )
