"""The rows the money tests start from.

An invoice test begins with a laboratory that already exists: a client with a tax
rate, one analyte, one method, one method-analyte with a price, and a released sample
carrying one released test. Two tests need a second sample, so that is here too.

They moved out of `tests/test_billing_interactions.py` when it passed the size a file
is read in one go: the seeding is not what those tests are about.
"""

from __future__ import annotations

from datetime import datetime, timezone

from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.billing import BillingRepository, Invoice
from specima.store.db import Database
from specima.store.money_reports import aging
from specima.store.revenue_reports import revenue_by_client

START = datetime(2026, 4, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
SAMPLE = new_id("smp", clock=CLOCK, random_source=lambda n: b"\x02" * n)
METHOD = new_id("mth", clock=CLOCK, random_source=lambda n: b"\x03" * n)
ANALYTE = new_id("ana", clock=CLOCK, random_source=lambda n: b"\x04" * n)
METHOD_ANALYTE = new_id("mta", clock=CLOCK, random_source=lambda n: b"\x05" * n)
TEST = new_id("tst", clock=CLOCK, random_source=lambda n: b"\x06" * n)


def seed_release(database: Database, test_id: str, *, on: str = "2026-03-14") -> None:
    """Give a synthetic test the result and release event the bench writes."""
    result_id = new_id("res", clock=database.clock)
    database.execute(
        """
        INSERT INTO results (
            id, sample_test_id, value, qualifier, entered_at, entered_by,
            verified_at, verified_by, status
        ) VALUES (?, ?, '7.4', 'none', '2026-03-14T08:00:00Z', 'hala',
                  '2026-03-14T09:00:00Z', 'nour', 'released')
        """,
        (result_id, test_id),
    )
    database.execute(
        """
        INSERT INTO audit_entries (id, at, actor, action, entity_type, entity_id)
        VALUES (?, ?, 'nour', 'result.release', 'result', ?)
        """,
        (new_id("aud", clock=database.clock), f"{on}T10:00:00Z", result_id),
    )


def _seed(database: Database) -> None:
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO clients (
            id, code, name, tax_rate_bp, payment_terms_days, created_at, updated_at
        ) VALUES (?, 'NW-1', 'Northline Water', 500, 30, ?, ?)
        """,
        (CLIENT, now, now),
    )
    database.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (ANALYTE, now),
    )
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (METHOD, now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (METHOD_ANALYTE, METHOD, ANALYTE, now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (SAMPLE, CLIENT, now, now),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (TEST, SAMPLE, METHOD_ANALYTE),
    )
    seed_release(database, TEST)


def _seed_second_test(database: Database) -> None:
    """A second released test, so a period can carry two invoices."""
    now = format_instant(START)
    sample = new_id("smp", clock=CLOCK, random_source=lambda n: b"\x07" * n)
    test = new_id("tst", clock=CLOCK, random_source=lambda n: b"\x08" * n)
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0002', ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (sample, CLIENT, now, now),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (test, sample, METHOD_ANALYTE),
    )
    seed_release(database, test)


def _issued_invoice(database: Database) -> Invoice:
    repo = BillingRepository(database)
    built = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    return repo.issue_invoice(actor="nour", invoice_id=built.id)


def _payment(database: Database, amount: str, reference: str = "PAY-1") -> str:
    return BillingRepository(database).record_payment(
        actor="nour",
        client_id=CLIENT,
        amount=amount,
        method="bank_transfer",
        received_on="2026-04-05",
        reference=reference,
    )


def _aging_total(database: Database) -> int:
    return sum(int(row["outstanding_cents"]) for row in aging(database, at="2026-04-30"))


def _revenue_row(database: Database) -> dict[str, object]:
    rows = revenue_by_client(database, since="2026-03-01T00:00:00Z", until="2026-05-01T00:00:00Z")
    assert len(rows) == 1
    return rows[0]
