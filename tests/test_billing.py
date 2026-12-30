"""Invoices, payments and allocations."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from billing_setup import seed_release
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, RuleViolation, StateError
from specima.ids import new_id
from specima.store.billing import BillingRepository, Invoice
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.money_reports import aging

START = datetime(2026, 4, 30, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
SAMPLE = new_id("smp", clock=CLOCK, random_source=lambda n: b"\x02" * n)
METHOD = new_id("mth", clock=CLOCK, random_source=lambda n: b"\x03" * n)
ANALYTE = new_id("ana", clock=CLOCK, random_source=lambda n: b"\x04" * n)
METHOD_ANALYTE = new_id("mta", clock=CLOCK, random_source=lambda n: b"\x05" * n)
TEST = new_id("tst", clock=CLOCK, random_source=lambda n: b"\x06" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    _seed(handle)
    yield handle
    handle.close()


def _second_released_test(database: Database) -> None:
    """A second released test, so one period can legitimately carry two invoices."""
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


def test_an_invoice_is_built_from_released_tests_with_tax(database: Database) -> None:
    invoice = BillingRepository(database).build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert invoice.net_cents == 2500
    assert invoice.tax_cents == 125
    assert invoice.total_cents == 2625
    assert invoice.status == "draft"
    assert invoice.number == "INV-2026-00001"
    assert invoice.due_date == "2026-04-30"


def test_an_empty_period_is_a_rule_violation(database: Database) -> None:
    with pytest.raises(RuleViolation):
        BillingRepository(database).build_invoice(
            actor="nour",
            client_id=CLIENT,
            period_start="2026-04-01",
            period_end="2026-04-30",
            issue_date="2026-04-30",
        )


def test_issuing_and_paying_an_invoice_moves_its_status(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    issued = repo.issue_invoice(actor="nour", invoice_id=invoice.id)
    assert issued.status == "issued"
    payment_id = repo.record_payment(
        actor="nour",
        client_id=CLIENT,
        amount="10.00",
        method="bank_transfer",
        received_on="2026-04-05",
        reference="PAY-1",
    )
    part = repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="10.00")
    assert part.status == "part_paid"
    assert part.outstanding_cents == 1625


def test_an_allocation_cannot_exceed_the_invoice_balance(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    repo.issue_invoice(actor="nour", invoice_id=invoice.id)
    payment_id = repo.record_payment(
        actor="nour",
        client_id=CLIENT,
        amount="100.00",
        method="cash",
        received_on="2026-04-05",
        reference="PAY-2",
    )
    with pytest.raises(RuleViolation):
        repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="30.00")


def test_a_draft_invoice_cannot_take_money(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    payment_id = repo.record_payment(
        actor="nour",
        client_id=CLIENT,
        amount="10.00",
        method="cash",
        received_on="2026-04-05",
        reference="PAY-3",
    )
    with pytest.raises(StateError):
        repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="10.00")


def test_a_payment_cannot_be_spread_beyond_its_own_amount(database: Database) -> None:
    repo = BillingRepository(database)
    first = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    repo.issue_invoice(actor="nour", invoice_id=first.id)
    _second_released_test(database)
    second = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    repo.issue_invoice(actor="nour", invoice_id=second.id)
    payment_id = repo.record_payment(
        actor="nour",
        client_id=CLIENT,
        amount="20.00",
        method="cash",
        received_on="2026-04-05",
        reference="PAY-4",
    )
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=first.id, amount="20.00")
    with pytest.raises(RuleViolation):
        repo.allocate(actor="nour", payment_id=payment_id, invoice_id=second.id, amount="10.00")


def test_a_credit_note_reduces_the_balance_not_the_total(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    repo.issue_invoice(actor="nour", invoice_id=invoice.id)
    credited = repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="6.25",
        reason="sample re-run not chargeable",
        issued_on="2026-04-02",
    )
    assert credited.total_cents == 2625, "the invoice still asks what it was issued for"
    assert credited.total_cents == credited.net_cents + credited.tax_cents
    assert credited.credited_cents == 625
    assert credited.outstanding_cents == 2000


def test_a_credit_larger_than_the_balance_is_refused(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    repo.issue_invoice(actor="nour", invoice_id=invoice.id)
    with pytest.raises(RuleViolation):
        repo.credit_note(
            actor="nour",
            invoice_id=invoice.id,
            amount="99.00",
            reason="too much",
            issued_on="2026-04-02",
        )


def test_a_draft_invoice_cannot_be_credited(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    with pytest.raises(StateError):
        repo.credit_note(
            actor="nour",
            invoice_id=invoice.id,
            amount="1.00",
            reason="draft",
            issued_on="2026-04-02",
        )


def test_aging_buckets_outstanding_invoices_by_days_late(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    repo.issue_invoice(actor="nour", invoice_id=invoice.id)
    buckets = {row["bucket"]: row["outstanding_cents"] for row in aging(database, at="2026-05-15")}
    assert buckets["1-30"] == 2625
    assert buckets["current"] == 0
    settled = {row["bucket"]: row["outstanding_cents"] for row in aging(database, at="2026-04-01")}
    assert settled["current"] == 2625


def test_an_unpaid_invoice_can_be_voided(database: Database) -> None:
    repository = BillingRepository(database)
    invoice = _built_invoice(repository)
    voided = repository.void_invoice(actor="nour", invoice_id=invoice.id, reason="wrong period")
    assert voided.status == "void"
    entries = database.query_all(
        "SELECT after_json FROM audit_entries WHERE action = 'invoice.void'"
    )
    assert entries
    assert "wrong period" in str(entries[0]["after_json"])


def test_a_paid_invoice_is_not_voided(database: Database) -> None:
    repository = BillingRepository(database)
    invoice = _built_invoice(repository)
    repository.issue_invoice(actor="nour", invoice_id=invoice.id)
    database.execute("UPDATE invoices SET paid_cents = 100 WHERE id = ?", (invoice.id,))
    with pytest.raises(RuleViolation):
        repository.void_invoice(actor="nour", invoice_id=invoice.id, reason="oops")


def _count(database: Database, table: str) -> int:
    """How many rows one table holds, as a plain int."""
    row = database.query_one(f"SELECT count(*) AS n FROM {table}")
    assert row is not None
    return int(row["n"])


def _built_invoice(repository: BillingRepository) -> Invoice:
    """One draft invoice over the seeded released test."""
    return repository.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )


def test_a_preview_says_what_the_built_invoice_says(database: Database) -> None:
    repository = BillingRepository(database)
    draft = repository.draft_invoice(
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    invoice = _built_invoice(repository)
    assert draft.net_cents == invoice.net_cents
    assert draft.tax_cents == invoice.tax_cents
    assert draft.total_cents == invoice.total_cents
    assert draft.due_date == invoice.due_date
    assert draft.client_code == "NW-1"
    assert [test_id for test_id, _ in draft.lines] == [TEST]


def test_a_preview_writes_no_invoice(database: Database) -> None:
    repository = BillingRepository(database)
    repository.draft_invoice(
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert _count(database, "invoices") == 0
    assert _count(database, "invoice_lines") == 0


def test_a_preview_of_an_empty_period_is_refused(database: Database) -> None:
    with pytest.raises(RuleViolation):
        BillingRepository(database).draft_invoice(
            client_id=CLIENT,
            period_start="2026-04-01",
            period_end="2026-04-30",
            issue_date="2026-04-30",
        )


def test_a_credit_note_number_names_its_own_series(database: Database) -> None:
    repository = BillingRepository(database)
    invoice = _built_invoice(repository)
    repository.issue_invoice(actor="nour", invoice_id=invoice.id)
    repository.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="10.00",
        reason="sampling error",
        issued_on="2026-04-02",
    )
    row = database.query_one("SELECT number FROM credit_notes")
    assert row is not None
    assert row["number"] == "CRN-2026-00001"


def test_a_payment_cannot_be_received_in_the_future(database: Database) -> None:
    """Money cannot arrive tomorrow, so a date after the reference clock is refused.

    The clock the database was opened with is the reference every other date is
    measured against, so a payment dated after it would be counted in the receivables
    and the revenue of a period that has not happened, and the client's balance would
    read settled before the cash exists.
    """
    client = database.query_one("SELECT id FROM clients")
    assert client is not None
    with pytest.raises(InputError, match="in the future"):
        BillingRepository(database).record_payment(
            actor="nour",
            client_id=str(client["id"]),
            amount="100.00",
            method="cash",
            received_on="2026-06-01",
            reference="PAY-FUTURE",
        )


def test_a_payment_on_the_reference_day_is_accepted(database: Database) -> None:
    """The rule is "after today", not "today or later": cash received this morning
    is recorded the same day it arrives."""
    client = database.query_one("SELECT id FROM clients")
    assert client is not None
    recorded = BillingRepository(database).record_payment(
        actor="nour",
        client_id=str(client["id"]),
        amount="100.00",
        method="cash",
        received_on="2026-04-30",
        reference="PAY-TODAY",
    )
    assert recorded.startswith("pay_")


def test_an_invoice_cannot_be_issued_twice(database: Database) -> None:
    """Issuing is the moment the invoice becomes a document; a second issue would
    renumber it and move its balance to a new date."""
    client = database.query_one("SELECT id FROM clients")
    assert client is not None
    billing = BillingRepository(database)
    built = billing.build_invoice(
        actor="nour",
        client_id=str(client["id"]),
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-04-01",
    )
    billing.issue_invoice(actor="nour", invoice_id=built.id)
    with pytest.raises(StateError):
        billing.issue_invoice(actor="nour", invoice_id=built.id)
