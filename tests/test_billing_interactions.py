"""Money interactions: one invoice, several movements, and every report agrees.

The defects that matter in billing are not in a single feature, they are in the
seam between them: a credit note issued after a payment, a void attempted after a
credit, an allocation that must see both. Each test here puts two or three
movements on the same invoice and then asks every consumer of the balance - the
record, the aging report, the revenue report and the export - for the same
number.
"""

from __future__ import annotations

from collections.abc import Iterator
from importlib import resources
from pathlib import Path

import pytest

from billing_setup import (
    CLIENT,
    CLOCK,
    METHOD_ANALYTE,
    START,
    TEST,
    _aging_total,
    _issued_invoice,
    _payment,
    _revenue_row,
    _seed,
    _seed_second_test,
)
from specima.clock import format_instant
from specima.domain.balance import outstanding_cents, split_tax, status_after_money
from specima.errors import InputError, NotFoundError, RuleViolation, StateError
from specima.ids import new_id
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.files import invoice_rows
from specima.store.invoice_lines import lines_for_invoice
from specima.store.invoicing import draft_invoice
from specima.store.migrations import apply_migrations
from specima.store.money_reports import aging, receivables
from specima.store.payment_ledger import (
    list_payments,
    payments_for_invoice,
    receipt_for,
)
from specima.store.statements import client_statement


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    _seed(handle)
    yield handle
    handle.close()


def test_a_credit_and_a_payment_settle_the_invoice_and_every_report_agrees(
    database: Database,
) -> None:
    """Credit 6.25, pay 20.00, and the invoice is closed everywhere at once."""
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    assert (invoice.net_cents, invoice.tax_cents, invoice.total_cents) == (2500, 125, 2625)

    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="6.25",
        reason="re-run not chargeable",
        issued_on="2026-04-02",
    )
    payment_id = _payment(database, "20.00")
    settled = repo.allocate(
        actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="20.00"
    )

    assert settled.total_cents == 2625, "a credit note never rewrites what was invoiced"
    assert settled.total_cents == settled.net_cents + settled.tax_cents
    assert settled.credited_cents == 625
    assert settled.paid_cents == 2000
    assert settled.outstanding_cents == 0
    assert settled.status == "paid"

    assert _aging_total(database) == 0
    row = _revenue_row(database)
    assert row["total_cents"] == 2625
    assert row["paid_cents"] == 2000
    assert row["credited_cents"] == 625
    assert row["outstanding_cents"] == 0

    exported = invoice_rows(database)[0]
    assert exported["outstanding_cents"] == settled.outstanding_cents
    assert exported["credited_cents"] == 625


def test_a_credit_note_alone_closes_an_invoice_no_cash_will_cover(database: Database) -> None:
    """A fully credited invoice is settled, not a receivable that never dies."""
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    credited = repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="26.25",
        reason="work withdrawn",
        issued_on="2026-04-02",
    )
    assert credited.credited_cents == 2625
    assert credited.outstanding_cents == 0
    assert credited.status == "paid"
    assert _aging_total(database) == 0
    assert _revenue_row(database)["outstanding_cents"] == 0
    assert _revenue_row(database)["credited_cents"] == 2625


def test_a_credit_note_reverses_the_tax_the_invoice_charged(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="10.50",
        reason="duplicate line",
        issued_on="2026-04-02",
    )
    note = database.query_one("SELECT amount_cents, net_cents, tax_cents FROM credit_notes")
    assert note is not None
    assert int(note["amount_cents"]) == 1050
    assert int(note["net_cents"]) == 1000
    assert int(note["tax_cents"]) == 50
    assert int(note["net_cents"]) + int(note["tax_cents"]) == int(note["amount_cents"])


def test_an_allocation_cannot_reach_into_a_credited_part(database: Database) -> None:
    """The invoice still shows its full total; the credit is not available to pay."""
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="6.25",
        reason="re-run not chargeable",
        issued_on="2026-04-02",
    )
    payment_id = _payment(database, "30.00")
    with pytest.raises(RuleViolation, match="larger than the invoice balance"):
        repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="20.01")
    allowed = repo.allocate(
        actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="20.00"
    )
    assert allowed.outstanding_cents == 0
    assert allowed.paid_cents + allowed.credited_cents == allowed.total_cents


def test_a_void_invoice_leaves_the_receivables_and_the_revenue(database: Database) -> None:
    """A voided invoice keeps its number and stops being money owed or earned."""
    repo = BillingRepository(database)
    kept = _issued_invoice(database)
    _seed_second_test(database)
    second = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    voided = repo.issue_invoice(actor="nour", invoice_id=second.id)
    repo.void_invoice(actor="nour", invoice_id=voided.id, reason="raised against the wrong client")

    assert _aging_total(database) == kept.total_cents
    row = _revenue_row(database)
    assert row["invoices"] == 1
    assert row["total_cents"] == kept.total_cents


def test_a_void_is_refused_once_a_credit_note_exists(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="6.25",
        reason="re-run not chargeable",
        issued_on="2026-04-02",
    )
    with pytest.raises(RuleViolation, match="credited, not voided"):
        repo.void_invoice(actor="nour", invoice_id=invoice.id, reason="changed our mind")


def test_a_void_is_refused_once_money_arrived(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    payment_id = _payment(database, "5.00")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="5.00")
    with pytest.raises(RuleViolation, match="credited, not voided"):
        repo.void_invoice(actor="nour", invoice_id=invoice.id, reason="changed our mind")


def test_a_partial_payment_and_a_partial_credit_leave_one_number(
    database: Database,
) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="1.25",
        reason="small adjustment",
        issued_on="2026-04-02",
    )
    payment_id = _payment(database, "10.00")
    after = repo.allocate(
        actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="10.00"
    )
    assert after.status == "part_paid"
    assert after.outstanding_cents == 1500
    assert _aging_total(database) == 1500
    assert _revenue_row(database)["outstanding_cents"] == 1500
    assert invoice_rows(database)[0]["outstanding_cents"] == 1500


def test_a_payment_cannot_be_allocated_to_a_closed_invoice(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="26.25",
        reason="work withdrawn",
        issued_on="2026-04-02",
    )
    payment_id = _payment(database, "5.00")
    with pytest.raises(StateError, match="open invoice"):
        repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="1.00")


def test_the_balance_rule_is_the_same_one_everywhere() -> None:
    """The arithmetic itself: one function, and the states it implies."""
    assert outstanding_cents(total_cents=2625, paid_cents=2000, credited_cents=625) == 0
    assert outstanding_cents(total_cents=2625, paid_cents=0, credited_cents=0) == 2625
    assert outstanding_cents(total_cents=2625, paid_cents=0, credited_cents=0, voided=True) == 0
    assert outstanding_cents(total_cents=100, paid_cents=90, credited_cents=20) == 0
    assert status_after_money("issued", total_cents=100, paid_cents=100, credited_cents=0) == "paid"
    assert status_after_money("issued", total_cents=100, paid_cents=0, credited_cents=100) == "paid"
    assert (
        status_after_money("issued", total_cents=100, paid_cents=40, credited_cents=0)
        == "part_paid"
    )
    assert status_after_money("draft", total_cents=100, paid_cents=0, credited_cents=0) == "draft"
    assert status_after_money("void", total_cents=100, paid_cents=0, credited_cents=0) == "void"


def test_a_tax_split_never_loses_a_cent() -> None:
    for amount in (1, 7, 105, 1050, 2625, 999999):
        for rate in (0, 500, 1400, 10000):
            net, tax = split_tax(amount, rate)
            assert net + tax == amount
            assert 0 <= net <= amount


def test_the_migration_repairs_an_invoice_a_credit_note_had_rewritten(
    database: Database,
) -> None:
    """The old shape: a credit folded into the total, and no split on the note.

    Applying the repair statements again to a row in the old shape is what an
    installation that already issued credit notes goes through on upgrade.
    """
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="10.50",
        reason="duplicate line",
        issued_on="2026-04-02",
    )
    database.execute(
        "UPDATE invoices SET total_cents = net_cents + tax_cents - 1050, credited_cents = 0"
        " WHERE id = ?",
        (invoice.id,),
    )
    database.execute(
        "UPDATE credit_notes SET net_cents = 0, tax_cents = 0 WHERE invoice_id = ?",
        (invoice.id,),
    )
    repair = resources.files("specima.store.sql").joinpath("0010_invoice_credits.sql").read_text()
    for statement in [part for part in repair.split(";") if part.strip()]:
        if "ALTER TABLE" in statement:
            continue
        database.execute(statement)
    repaired = repo.get_invoice(invoice.id)
    assert repaired.total_cents == repaired.net_cents + repaired.tax_cents == 2625
    assert repaired.credited_cents == 1050
    assert repaired.outstanding_cents == 1575
    note = database.query_one(
        "SELECT net_cents, tax_cents FROM credit_notes WHERE invoice_id = ?", (invoice.id,)
    )
    assert note is not None
    assert int(note["net_cents"]) == 1000
    assert int(note["tax_cents"]) == 50


def test_building_the_same_period_twice_does_not_bill_twice(database: Database) -> None:
    """The docstring promised this and the query did not do it: no test is billed twice."""
    repo = BillingRepository(database)
    first = _issued_invoice(database)
    with pytest.raises(RuleViolation, match="nothing released"):
        repo.build_invoice(
            actor="nour",
            client_id=CLIENT,
            period_start="2026-03-01",
            period_end="2026-03-31",
            issue_date="2026-03-31",
        )
    rows = database.query_all("SELECT count(*) AS count FROM invoice_lines")
    assert int(rows[0]["count"]) == 1
    assert first.total_cents == 2625


def test_a_voided_invoice_lets_the_work_be_billed_again(database: Database) -> None:
    """Voiding exists so a wrong invoice can be replaced: its lines stop blocking."""
    repo = BillingRepository(database)
    first = _issued_invoice(database)
    repo.void_invoice(actor="nour", invoice_id=first.id, reason="raised against the wrong period")
    again = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert again.id != first.id
    assert again.total_cents == first.total_cents
    assert again.status == "draft"


def test_the_statement_reconciles_with_the_invoice_balances(database: Database) -> None:
    """The statement's closing figure is the sum of the balance rule's figures.

    Two numbers for one debt is the failure this is watching for: an invoice, a
    credit note and a payment move the statement by exactly what they move the
    invoice by.
    """
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="6.25",
        reason="re-run not chargeable",
        issued_on="2026-04-02",
    )
    payment_id = _payment(database, "10.00")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="10.00")

    statement = client_statement(
        database, client_code="NW-1", since="2026-03-01", until="2026-04-30"
    )

    balances = [
        repo.get_invoice(str(row["id"])).outstanding_cents
        for row in database.query_all("SELECT id FROM invoices")
    ]
    assert statement["closing_cents"] == sum(balances) == 1000
    assert statement["opening_cents"] == 0
    assert statement["invoiced_cents"] == 2625
    assert statement["credited_cents"] == 625
    assert statement["paid_cents"] == 1000
    assert (
        statement["closing_cents"]
        == statement["opening_cents"]
        + statement["invoiced_cents"]
        - statement["credited_cents"]
        - statement["paid_cents"]
    )


def test_the_statement_opens_with_what_was_owed_before_the_window(database: Database) -> None:
    """A statement for April starts with what March left, not with zero."""
    _issued_invoice(database)
    statement = client_statement(
        database, client_code="NW-1", since="2026-04-01", until="2026-04-30"
    )
    assert statement["opening_cents"] == 2625
    assert statement["invoiced_cents"] == 0
    assert statement["closing_cents"] == 2625


def test_a_voided_invoice_is_not_on_the_statement(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.void_invoice(actor="nour", invoice_id=invoice.id, reason="wrong client on the work")
    statement = client_statement(
        database, client_code="NW-1", since="2026-03-01", until="2026-04-30"
    )
    assert statement["invoiced_cents"] == 0
    assert statement["closing_cents"] == 0


def test_a_payment_in_the_window_does_not_move_the_opening_figure(database: Database) -> None:
    """Document dates, not allocation dates: April's payment is April's movement."""
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    payment_id = _payment(database, "10.00")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="10.00")
    april = client_statement(database, client_code="NW-1", since="2026-04-01", until="2026-04-30")
    assert april["opening_cents"] == 2625
    assert april["paid_cents"] == 1000
    assert april["closing_cents"] == 1625


def test_a_statement_for_an_unknown_client_is_unusable(database: Database) -> None:
    with pytest.raises(NotFoundError, match="no such client"):
        client_statement(database, client_code="NW-9", since="2026-03-01", until="2026-04-30")


def test_a_statement_window_that_runs_backwards_is_unusable(database: Database) -> None:
    with pytest.raises(InputError, match="before it starts"):
        client_statement(database, client_code="NW-1", since="2026-04-30", until="2026-03-01")


def test_a_reversed_payment_leaves_the_statement_and_the_invoice(database: Database) -> None:
    """Money that never existed cannot keep an invoice looking paid."""
    repo = BillingRepository(database)
    _issued_invoice(database)
    payment_id = _payment(database, "10.00", reference="PAY-BOUNCE")

    before = client_statement(database, client_code="NW-1", since="2026-04-01", until="2026-04-30")
    assert before["paid_cents"] == 1000

    reversed_payment = repo.reverse_payment(
        actor="nour", payment_id=payment_id, reason="the cheque bounced"
    )
    assert reversed_payment["status"] == "reversed"

    after = client_statement(database, client_code="NW-1", since="2026-04-01", until="2026-04-30")
    assert after["paid_cents"] == 0
    assert after["closing_cents"] == before["closing_cents"] + 1000
    unapplied = list_payments(database)
    assert unapplied[0]["unapplied_cents"] == 0, "reversed money is not a client credit"


def test_an_allocated_payment_cannot_be_reversed(database: Database) -> None:
    """The invoice it paid would be wrong too, so the reversal is refused."""
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    payment_id = _payment(database, "10.00")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="10.00")
    with pytest.raises(RuleViolation, match="allocated cannot be reversed"):
        repo.reverse_payment(actor="nour", payment_id=payment_id, reason="entered twice")
    assert repo.get_invoice(invoice.id).paid_cents == 1000


def test_a_payment_is_not_reversed_twice(database: Database) -> None:
    repo = BillingRepository(database)
    payment_id = _payment(database, "5.00")
    repo.reverse_payment(actor="nour", payment_id=payment_id, reason="duplicate entry")
    with pytest.raises(StateError, match="already reversed"):
        repo.reverse_payment(actor="nour", payment_id=payment_id, reason="duplicate entry")


def test_a_reversed_payment_is_audited_with_its_reason(database: Database) -> None:
    repo = BillingRepository(database)
    payment_id = _payment(database, "5.00")
    repo.reverse_payment(actor="nour", payment_id=payment_id, reason="wrong client")
    entries = database.query_all(
        "SELECT after_json FROM audit_entries WHERE action = 'payment.reverse'"
    )
    assert entries
    assert "wrong client" in str(entries[0]["after_json"])


def test_the_credit_notes_of_an_invoice_add_up_to_what_it_was_credited(
    database: Database,
) -> None:
    """The credits are the only record of the reduction, so they must reconcile."""
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.credit_note(
        actor="nour", invoice_id=invoice.id, amount="6.25", reason="re-run", issued_on="2026-04-02"
    )
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="1.05",
        reason="rounding",
        issued_on="2026-04-03",
    )

    notes = repo.credit_notes(invoice.id)
    after = repo.get_invoice(invoice.id)

    assert [note["number"] for note in notes] == sorted(note["number"] for note in notes)
    assert sum(note["amount_cents"] for note in notes) == after.credited_cents == 730
    assert (
        sum(note["net_cents"] for note in notes) + sum(note["tax_cents"] for note in notes) == 730
    )
    assert after.outstanding_cents == after.total_cents - after.paid_cents - after.credited_cents


def test_an_invoice_without_credit_notes_lists_none(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    assert repo.credit_notes(invoice.id) == []


def test_the_credit_notes_of_an_unknown_invoice_are_refused(database: Database) -> None:
    with pytest.raises(InputError, match="identifier"):
        BillingRepository(database).credit_notes("not-an-invoice-id")


def test_a_payments_allocations_add_up_to_what_was_applied(database: Database) -> None:
    """One payment can pay several invoices, and the rows must say which."""
    repo = BillingRepository(database)
    first = _issued_invoice(database)
    _seed_second_test(database)
    second = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    repo.issue_invoice(actor="nour", invoice_id=second.id)
    payment_id = _payment(database, "30.00")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=first.id, amount="20.00")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=second.id, amount="10.00")

    allocations = repo.allocations(payment_id)
    listed = list_payments(database)[0]

    assert sum(item["amount_cents"] for item in allocations) == listed["allocated_cents"] == 3000
    assert listed["unapplied_cents"] == 0
    assert {item["invoice"] for item in allocations} == {first.number, second.number}


def test_a_payment_that_paid_nothing_lists_no_allocations(database: Database) -> None:
    repo = BillingRepository(database)
    payment_id = _payment(database, "5.00")
    assert repo.allocations(payment_id) == []
    assert list_payments(database)[0]["unapplied_cents"] == 500


def test_the_receivables_and_the_aging_report_the_same_debt(database: Database) -> None:
    """Two reports, one definition: the sum of the invoice balances as of a day."""
    repo = BillingRepository(database)
    first = _issued_invoice(database)
    _seed_second_test(database)
    second = repo.build_invoice(
        actor="nour",
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    repo.issue_invoice(actor="nour", invoice_id=second.id)
    payment_id = _payment(database, "10.00")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=first.id, amount="10.00")
    repo.credit_note(
        actor="nour", invoice_id=first.id, amount="6.25", reason="re-run", issued_on="2026-04-02"
    )

    receivables_rows = receivables(database, at="2026-04-30")
    aging_total = sum(int(row["outstanding_cents"]) for row in aging(database, at="2026-04-30"))

    assert len(receivables_rows) == 1
    assert receivables_rows[0]["client"] == "NW-1"
    assert receivables_rows[0]["invoices"] == 2
    assert receivables_rows[0]["outstanding_cents"] == aging_total == 3625


def test_a_payment_that_arrives_later_does_not_change_an_earlier_aging(database: Database) -> None:
    """The report is as of its own date: April's cash is not March's."""
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    payment_id = _payment(database, "10.00")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="10.00")

    march = sum(int(row["outstanding_cents"]) for row in aging(database, at="2026-03-31"))
    april = sum(int(row["outstanding_cents"]) for row in aging(database, at="2026-04-30"))

    assert march == 2625, "the payment arrived in April"
    assert april == 1625


def test_a_voided_invoice_is_not_in_the_receivables(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    repo.void_invoice(actor="nour", invoice_id=invoice.id, reason="wrong client")
    assert receivables(database, at="2026-04-30") == []


def test_the_statement_and_the_invoice_balances_differ_only_by_unapplied_cash(
    database: Database,
) -> None:
    """Cash received but not applied is a credit, not a settled invoice."""
    _issued_invoice(database)
    _payment(database, "5.00")

    statement = client_statement(
        database, client_code="NW-1", since="2026-03-01", until="2026-04-30"
    )
    unapplied = sum(int(row["unapplied_cents"]) for row in list_payments(database))
    invoice_balances = sum(
        int(row["outstanding_cents"]) for row in receivables(database, at="2026-04-30")
    )

    assert unapplied == 500
    assert statement["closing_cents"] + unapplied == invoice_balances == 2625


def test_one_payment_settles_two_invoices_and_nothing_is_left_unapplied(
    database: Database,
) -> None:
    """The ordinary month: two invoices, one transfer, allocated across both.

    The interaction the reports have to survive: a payment is applied to two
    documents, each closes on its own, the payment's allocations add up to its
    amount, and the statement and the aging agree with both invoices.
    """
    repo = BillingRepository(database)
    first = _issued_invoice(database)
    assert first.total_cents == 2625
    _seed_second_test(database)
    second = _issued_invoice(database)
    assert second.total_cents == 2625

    payment_id = _payment(database, "52.50", reference="PAY-TWO")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=first.id, amount="26.25")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=second.id, amount="26.25")

    assert repo.get_invoice(first.id).outstanding_cents == 0
    assert repo.get_invoice(second.id).outstanding_cents == 0
    allocations = repo.allocations(payment_id)
    assert sum(int(row["amount_cents"]) for row in allocations) == 5250
    assert {row["invoice"] for row in allocations} == {first.number, second.number}
    assert _aging_total(database) == 0
    statement = client_statement(
        database, client_code="NW-1", since="2026-03-01", until="2026-04-30"
    )
    assert statement["closing_cents"] == 0


def test_a_payment_cannot_be_spread_beyond_its_amount(database: Database) -> None:
    """The guard that keeps the allocations honest across documents."""
    repo = BillingRepository(database)
    first = _issued_invoice(database)
    _seed_second_test(database)
    second = _issued_invoice(database)
    payment_id = _payment(database, "40.00", reference="PAY-SHORT")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=first.id, amount="26.25")
    with pytest.raises(RuleViolation, match="larger than the payment"):
        repo.allocate(actor="nour", payment_id=payment_id, invoice_id=second.id, amount="13.76")


def test_cash_received_but_not_applied_is_named_beside_the_closing_figure(
    database: Database,
) -> None:
    """The one place the statement and the invoice balances legitimately differ.

    A client hands over 10.00 and nobody applies it to an invoice. The client's
    statement counts it - they paid - while the invoice still shows the full
    balance, because an invoice only knows about allocations. The statement says
    how much of the money is unapplied, and the two views differ by exactly that.
    """
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    _payment(database, "10.00", reference="PAY-UNALLOCATED")

    statement = client_statement(
        database, client_code="NW-1", since="2026-03-01", until="2026-04-30"
    )
    assert statement["paid_cents"] == 1000
    assert statement["unapplied_cents"] == 1000
    assert statement["closing_cents"] == 1625
    balances = repo.get_invoice(invoice.id).outstanding_cents
    assert balances == 2625
    assert balances == statement["closing_cents"] + statement["unapplied_cents"]


def test_applied_cash_leaves_nothing_unapplied(database: Database) -> None:
    repo = BillingRepository(database)
    invoice = _issued_invoice(database)
    payment_id = _payment(database, "26.25")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="26.25")
    statement = client_statement(
        database, client_code="NW-1", since="2026-03-01", until="2026-04-30"
    )
    assert statement["unapplied_cents"] == 0
    assert statement["closing_cents"] == 0


def test_the_three_money_reports_agree_on_one_debt(database: Database) -> None:
    """Aging, receivables and the invoice balances must be one number.

    Three views of the same debt: what each client owes (`receivables`), how late
    it is (`aging`), and what each invoice still owes (`invoice show`). A credit
    note on one invoice and a partial payment on the other sit in the middle,
    because they are the two things that can make the three drift apart.
    """
    repo = BillingRepository(database)
    first = _issued_invoice(database)
    _seed_second_test(database)
    second = _issued_invoice(database)
    repo.credit_note(
        actor="nour",
        invoice_id=first.id,
        amount="6.25",
        reason="re-run not chargeable",
        issued_on="2026-04-02",
    )
    payment_id = _payment(database, "20.00", reference="PAY-PART")
    repo.allocate(actor="nour", payment_id=payment_id, invoice_id=second.id, amount="20.00")

    at = "2026-04-30"
    balances = sum(
        repo.get_invoice(invoice_id).outstanding_cents for invoice_id in (first.id, second.id)
    )
    aged = sum(int(row["outstanding_cents"]) for row in aging(database, at=at))
    owed = sum(int(row["outstanding_cents"]) for row in receivables(database, at=at))
    assert balances == 2625
    assert aged == owed == balances


def test_a_rushed_test_carries_its_agreed_surcharge_onto_the_invoice(database: Database) -> None:
    """The rush surcharge is a negotiated percentage, and the invoice has to apply it.

    The surcharge is not in the ordered price: `order_test` resolves the base price
    and the price list carries the percentage, so the invoice is the one place that
    turns the two into a charge. No test reached that branch, which is why the line
    that adds it was the only uncovered line in the invoice builder.
    """
    now = format_instant(START)
    list_id = new_id("prl", clock=CLOCK, random_source=lambda n: b"\x09" * n)
    database.execute(
        """
        INSERT INTO price_lists (id, client_id, name, effective_from, effective_to, created_at)
        VALUES (?, ?, '2026 rates', '2026-01-01', NULL, ?)
        """,
        (list_id, CLIENT, now),
    )
    database.execute(
        """
        INSERT INTO price_list_items (
            id, price_list_id, method_analyte_id, price_cents, rush_surcharge_bp
        ) VALUES (?, ?, ?, 2500, 400)
        """,
        (new_id("pli", clock=CLOCK, random_source=lambda n: b"\x0a" * n), list_id, METHOD_ANALYTE),
    )
    database.execute("UPDATE sample_tests SET rush = 1 WHERE id = ?", (TEST,))
    draft = draft_invoice(
        BillingRepository(database),
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert draft.lines == ((TEST, 2600),)
    assert draft.net_cents == 2600
    assert draft.tax_cents == 130
    assert draft.total_cents == 2730


def test_a_rushed_test_without_an_agreed_surcharge_is_charged_its_price(
    database: Database,
) -> None:
    """Rush with no percentage agreed is not a licence to invent a charge."""
    database.execute("UPDATE sample_tests SET rush = 1 WHERE id = ?", (TEST,))
    draft = draft_invoice(
        BillingRepository(database),
        client_id=CLIENT,
        period_start="2026-03-01",
        period_end="2026-03-31",
        issue_date="2026-03-31",
    )
    assert draft.lines == ((TEST, 2500),)
    assert draft.net_cents == 2500


def test_an_invoice_period_that_runs_backwards_is_unusable(database: Database) -> None:
    """A period that ends before it starts would bill nothing and say nothing."""
    with pytest.raises(InputError):
        draft_invoice(
            BillingRepository(database),
            client_id=CLIENT,
            period_start="2026-03-31",
            period_end="2026-03-01",
            issue_date="2026-03-31",
        )


def test_a_credit_can_name_one_line_of_the_invoice(database: Database) -> None:
    """The case a laboratory meets most: one test was not chargeable, the visit stands."""
    invoice = _issued_invoice(database)
    repo = BillingRepository(database)
    line = database.query_one(
        "SELECT id, amount_cents FROM invoice_lines WHERE invoice_id = ? AND position = 1",
        (invoice.id,),
    )
    assert line is not None
    credited = repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount="10.00",
        reason="re-run not chargeable",
        issued_on="2026-04-02",
        line_position=1,
    )
    assert credited.credited_cents == 1050
    note = database.query_one(
        "SELECT invoice_line_id, amount_cents FROM credit_notes WHERE invoice_id = ?",
        (invoice.id,),
    )
    assert note is not None
    assert note["invoice_line_id"] == line["id"]


def test_a_line_cannot_be_credited_for_more_than_it_charged(database: Database) -> None:
    invoice = _issued_invoice(database)
    repo = BillingRepository(database)
    with pytest.raises(RuleViolation, match="larger than the line"):
        repo.credit_note(
            actor="nour",
            invoice_id=invoice.id,
            amount="25.50",
            reason="more than the line charged",
            issued_on="2026-04-02",
            line_position=1,
        )


def test_two_credits_on_one_line_cannot_add_up_to_more_than_it(database: Database) -> None:
    invoice = _issued_invoice(database)
    repo = BillingRepository(database)
    line = database.query_one(
        "SELECT amount_cents FROM invoice_lines WHERE invoice_id = ? AND position = 1",
        (invoice.id,),
    )
    assert line is not None
    first = int(str(line["amount_cents"])) // 2
    repo.credit_note(
        actor="nour",
        invoice_id=invoice.id,
        amount=f"{first / 100:.2f}",
        reason="half",
        issued_on="2026-04-02",
        line_position=1,
    )
    with pytest.raises(RuleViolation, match="larger than the line"):
        repo.credit_note(
            actor="nour",
            invoice_id=invoice.id,
            amount=f"{(first + 50) / 100:.2f}",
            reason="the rest and more",
            issued_on="2026-04-03",
            line_position=1,
        )


def test_a_credit_on_a_line_the_invoice_does_not_have_is_refused(database: Database) -> None:
    invoice = _issued_invoice(database)
    with pytest.raises(NotFoundError, match="no such line"):
        BillingRepository(database).credit_note(
            actor="nour",
            invoice_id=invoice.id,
            amount="1.00",
            reason="wrong line",
            issued_on="2026-04-02",
            line_position=9,
        )


def test_the_payments_applied_to_one_invoice_can_be_listed(database: Database) -> None:
    """Reconciliation needs both directions: where a payment went, and what settled a bill."""
    invoice = _issued_invoice(database)
    repo = BillingRepository(database)
    first = _payment(database, "10.00", reference="PAY-A")
    second = _payment(database, "16.25", reference="PAY-B")
    repo.allocate(actor="nour", payment_id=first, invoice_id=invoice.id, amount="10.00")
    repo.allocate(actor="nour", payment_id=second, invoice_id=invoice.id, amount="16.25")
    rows = payments_for_invoice(database, invoice_id=invoice.id)
    assert [row["reference"] for row in rows] == ["PAY-A", "PAY-B"]
    assert sum(row["amount_cents"] for row in rows) == invoice.total_cents
    assert all(row["method"] == "bank_transfer" for row in rows)


def test_the_lines_of_an_invoice_add_up_to_its_net(database: Database) -> None:
    """The lines are the argument behind the total, so their sum is the total's net."""
    invoice = _issued_invoice(database)
    rows = lines_for_invoice(database, invoice_id=invoice.id)
    assert rows
    assert [row["position"] for row in rows] == list(range(1, len(rows) + 1))
    assert sum(row["amount_cents"] for row in rows) == invoice.net_cents
    assert all(row["amount_cents"] == row["quantity"] * row["unit_price_cents"] for row in rows)


def test_the_lines_of_an_unknown_invoice_are_refused(database: Database) -> None:
    with pytest.raises(NotFoundError, match="no such invoice"):
        lines_for_invoice(
            database, invoice_id=new_id("inv", clock=CLOCK, random_source=lambda n: b"\x0b" * n)
        )


def test_a_payment_reads_as_a_receipt(database: Database) -> None:
    """What a client asks for the moment the money leaves: who paid, how, and for what."""
    invoice = _issued_invoice(database)
    payment_id = _payment(database, "10.00", reference="PAY-R")
    BillingRepository(database).allocate(
        actor="nour", payment_id=payment_id, invoice_id=invoice.id, amount="10.00"
    )
    receipt = receipt_for(database, payment_id=payment_id)
    assert receipt["reference"] == "PAY-R"
    assert receipt["amount_cents"] == 1000
    assert receipt["allocated_cents"] == 1000
    assert receipt["unapplied_cents"] == 0
    assert receipt["client"]
    assert [item["invoice"] for item in receipt["applied_to"]] == [invoice.number]


def test_a_receipt_shows_the_money_no_invoice_has_claimed(database: Database) -> None:
    payment_id = _payment(database, "25.00", reference="PAY-U")
    receipt = receipt_for(database, payment_id=payment_id)
    assert receipt["allocated_cents"] == 0
    assert receipt["unapplied_cents"] == 2500
    assert receipt["applied_to"] == []


def test_a_receipt_for_an_unknown_payment_is_refused(database: Database) -> None:
    with pytest.raises(NotFoundError, match="no such payment"):
        receipt_for(
            database, payment_id=new_id("pay", clock=CLOCK, random_source=lambda n: b"\x0c" * n)
        )
