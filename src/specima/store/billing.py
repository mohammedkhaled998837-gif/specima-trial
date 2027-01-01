"""Billing: turning released work into invoices, and invoices into cash.

An invoice is built from released tests in a period, at the price the test was
ordered at (the price list in force that day, or the catalog price). The tax
rate is the client's, applied once to the net; the total is net plus tax.

Payments are recorded against a client and then allocated to invoices. An
allocation cannot exceed what the invoice still owes, and the invoice's status
follows the money: ``issued`` until something arrives, ``part_paid`` while a
balance remains, ``paid`` when it reaches zero. A credit note reduces what the
client owes without pretending the cash arrived.
"""

from collections.abc import Sequence
from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.domain.balance import Balance
from specima.domain.state import advance
from specima.errors import InputError, RuleViolation, StateError, require_found
from specima.ids import validate_id
from specima.records import Record, record
from specima.store import (
    credit_limit,
    invoicing,
    numbering,
    payment_apply,
    payment_ledger,
    payment_refunds,
    payments,
)
from specima.store import credit_notes as credit_notes_store
from specima.store.base import Repository
from specima.store.counters import bump
from specima.store.money_days import correction_steps
from specima.store.validation import require_text

INVOICE_STATUSES = ("draft", "issued", "part_paid", "paid", "void")


@record
class Invoice(Record):
    id: str
    number: str
    client_id: str
    status: str
    issue_date: str
    due_date: str
    net_cents: int
    tax_rate_bp: int
    tax_cents: int
    total_cents: int
    paid_cents: int
    credited_cents: int

    def as_dict(self) -> dict[str, Any]:
        """The invoice plus the amount still owed, which is computed, not stored."""
        return {**Record.as_dict(self), "outstanding_cents": self.outstanding_cents}

    @property
    def balance(self) -> Balance:
        """This invoice's money, in the one shape the balance rule speaks."""
        return Balance(
            total_cents=self.total_cents,
            paid_cents=self.paid_cents,
            credited_cents=self.credited_cents,
            status=self.status,
        )

    @property
    def outstanding_cents(self) -> int:
        return self.balance.outstanding_cents


class BillingRepository(Repository):
    """Builds invoices, records payments and allocates them."""

    # -- invoices -----------------------------------------------------------

    def build_invoice(
        self,
        *,
        actor: str,
        client_id: str,
        period_start: str,
        period_end: str,
        issue_date: str,
    ) -> Invoice:
        """Draft an invoice for every released test the client had in the period."""
        return invoicing.build_invoice(
            self,
            actor=actor,
            client_id=client_id,
            period_start=period_start,
            period_end=period_end,
            issue_date=issue_date,
        )

    def draft_invoice(
        self,
        *,
        client_id: str,
        period_start: str,
        period_end: str,
        issue_date: str,
    ) -> invoicing.InvoiceDraft:
        """What an invoice for the period would say, writing nothing."""
        return invoicing.draft_invoice(
            self,
            client_id=client_id,
            period_start=period_start,
            period_end=period_end,
            issue_date=issue_date,
        )

    def issue_invoice(
        self, *, actor: str, invoice_id: str, issued_on: str | None = None
    ) -> Invoice:
        """Issue a draft, optionally re-dating it to the day it was actually sent.

        An invoice built at the end of the month is often sent days later, and the
        date on the document is the one the client's terms run from. Re-dating it
        moves the due date with it, and a day that has not happened yet is refused:
        an invoice dated tomorrow would be overdue before it was sent.
        """
        invoice = self.get_invoice(invoice_id)
        if invoice.status != "draft":
            raise StateError(
                "Only a draft can be issued. " + correction_steps(self.database, invoice_id)
            )
        issue_date, due_date = invoicing.redated(
            self.database, invoice=invoice, issued_on=issued_on or invoice.issue_date
        )
        invoicing.check_replacement(self.database, invoice_id, issued_on or invoice.issue_date)
        credit_limit.refuse_over_credit_limit(self, invoice=invoice, issued_on=issue_date)
        bump(self.database, "invoices_issued")
        new_status = advance("invoice", invoice.status, "issue")
        if issued_on is None:
            self.database.execute(
                "UPDATE invoices SET status = ?, updated_at = ? WHERE id = ?",
                (new_status, self.database.now_text(), invoice_id),
            )
        else:
            self.database.execute(
                "UPDATE invoices SET status = ?, issue_date = ?, due_date = ?,"
                " updated_at = ? WHERE id = ?",
                (new_status, issue_date, due_date, self.database.now_text(), invoice_id),
            )
        self.audit.record(
            actor=actor, action="invoice.issue", entity_type="invoice", entity_id=invoice_id
        )
        return self.get_invoice(invoice_id)

    # -- payments -----------------------------------------------------------

    def record_payment(
        self,
        *,
        actor: str,
        client_id: str,
        amount: str,
        method: str,
        received_on: str,
        reference: str,
    ) -> str:
        """Record money received from a client, before it is allocated."""
        return payments.record_payment(
            self,
            actor=actor,
            client_id=client_id,
            amount=amount,
            method=method,
            received_on=received_on,
            reference=reference,
        )

    def allocate(self, *, actor: str, payment_id: str, invoice_id: str, amount: str) -> Invoice:
        """Apply part of a payment to an invoice."""
        return payments.allocate(
            self, actor=actor, payment_id=payment_id, invoice_id=invoice_id, amount=amount
        )

    def credit_note(
        self,
        *,
        actor: str,
        invoice_id: str,
        amount: str,
        reason: str,
        issued_on: str,
        line_position: int | None = None,
    ) -> Invoice:
        """Credit part of an open invoice back to the client, or one line of it."""
        return credit_notes_store.credit_note(
            self,
            actor=actor,
            invoice_id=invoice_id,
            amount=amount,
            reason=reason,
            issued_on=issued_on,
            line_position=line_position,
        )

    def apply_to_oldest(self, *, actor: str, payment_id: str) -> list[dict[str, Any]]:
        """Apply a payment to the client's oldest open invoices, in due-date order."""
        return payments.apply_to_oldest(self, actor=actor, payment_id=payment_id)

    def write_off(self, *, actor: str, invoice_id: str, reason: str, issued_on: str) -> Invoice:
        """Clear what an invoice still owes by crediting the whole of it."""
        return credit_notes_store.write_off(
            self, actor=actor, invoice_id=invoice_id, reason=reason, issued_on=issued_on
        )

    def void_invoice(self, *, actor: str, invoice_id: str, reason: str) -> Invoice:
        """Cancel an invoice that was never paid, keeping the number in the record.

        A voided invoice keeps its number: the sequence is what the accountant
        reconciles against, so the row stays and its status says it does not
        count. An invoice that has taken money is not voided; it is credited.
        """
        invoice = self.get_invoice(invoice_id)
        if invoice.paid_cents > 0 or invoice.credited_cents > 0:
            raise RuleViolation(
                "an invoice that has taken money or a credit note is credited, not voided. "
                + correction_steps(self.database, invoice_id),
                invoice_id=invoice_id,
                paid_cents=invoice.paid_cents,
                credited_cents=invoice.credited_cents,
            )
        if invoice.status == "void":
            raise StateError("Already void. " + correction_steps(self.database, invoice_id))
        new_status = advance("invoice", invoice.status, "void")
        clean_reason = require_text(reason, "reason")
        self.database.execute(
            "UPDATE invoices SET status = ?, updated_at = ?, voided_on = ?,"
            " voided_draft = ? WHERE id = ?",
            (
                new_status,
                self.database.now_text(),
                self.database.clock.today().isoformat(),
                int(invoice.status == "draft"),
                invoice_id,
            ),
        )
        self.audit.record(
            actor=actor,
            action="invoice.void",
            entity_type="invoice",
            entity_id=invoice_id,
            before={"status": invoice.status},
            after={"status": new_status, "reason": clean_reason},
        )
        return self.get_invoice(invoice_id)

    def reissue_invoice(self, *, actor: str, invoice_id: str, issued_on: str) -> Invoice:
        """Raise a replacement for a voided invoice, with the same lines and a new number."""
        return invoicing.reissue(self, actor=actor, invoice_id=invoice_id, issued_on=issued_on)

    def allocations(self, payment_id: str) -> list[dict[str, Any]]:
        """Where one payment went."""
        return payment_ledger.allocations_for(self.database, payment_id=payment_id)

    def credit_notes(self, invoice_id: str) -> list[dict[str, Any]]:
        """The credit notes issued against one invoice."""
        return credit_notes_store.credit_notes_for(self.database, invoice_id=invoice_id)

    def reverse_payment(self, *, actor: str, payment_id: str, reason: str) -> dict[str, Any]:
        """Take back a payment that never reached an invoice."""
        return payments.reverse_payment(self, actor=actor, payment_id=payment_id, reason=reason)

    def apply_day(
        self, *, actor: str, on: str, client_code: str | None = None
    ) -> list[dict[str, Any]]:
        """Apply the money that arrived on one day to the oldest open invoices."""
        return payment_apply.apply_day(self, actor=actor, on=on, client_code=client_code)

    def late_fee_invoice(self, *, actor: str, invoice_id: str, as_of: str, rate_bp: int) -> Invoice:
        """Charge simple interest on an overdue balance, as its own numbered invoice."""
        return invoicing.late_fee_invoice(
            self, actor=actor, invoice_id=invoice_id, as_of=as_of, rate_bp=rate_bp
        )

    def apply_credit(
        self, *, actor: str, client_code: str, invoice_id: str, amount_cents: int | None = None
    ) -> dict[str, Any]:
        """Spend a client's unapplied money on one invoice, oldest money first."""
        return payment_apply.apply_credit(
            self,
            actor=actor,
            client_code=client_code,
            invoice_id=invoice_id,
            amount_cents=amount_cents,
        )

    def split_payment(
        self, *, actor: str, payment_id: str, lines: Sequence[tuple[str, str]]
    ) -> list[dict[str, Any]]:
        """Apply one payment across several invoices, in the order given."""
        return payment_apply.split_payment(self, actor=actor, payment_id=payment_id, lines=lines)

    def unapply_allocation(
        self,
        *,
        actor: str,
        payment_id: str,
        invoice_id: str,
        reason: str,
        allocation_id: str | None = None,
    ) -> dict[str, Any]:
        """Take an allocation off an invoice, putting the money back in the payment."""
        return payments.unapply_allocation(
            self,
            actor=actor,
            payment_id=payment_id,
            invoice_id=invoice_id,
            reason=reason,
            allocation_id=allocation_id,
        )

    def refund_from_credit(
        self,
        *,
        actor: str,
        client_code: str,
        amount: str,
        method: str,
        refunded_on: str,
        reason: str,
    ) -> dict[str, Any]:
        """Send money back out of a client's unapplied credit, oldest money first."""
        return payment_refunds.refund_from_credit(
            self,
            actor=actor,
            client_code=client_code,
            amount=amount,
            method=method,
            refunded_on=refunded_on,
            reason=reason,
        )

    def refund_payment(
        self,
        *,
        actor: str,
        payment_id: str,
        amount: str,
        method: str,
        refunded_on: str,
        reason: str,
    ) -> dict[str, Any]:
        """Send part of a payment back to the client, out of what is unapplied."""
        return payment_refunds.refund_payment(
            self,
            actor=actor,
            payment_id=payment_id,
            amount=amount,
            method=method,
            refunded_on=refunded_on,
            reason=reason,
        )

    def list_invoices(
        self,
        *,
        client_code: str | None = None,
        status: str | None = None,
        due_before: str | None = None,
    ) -> list[dict[str, Any]]:
        """Invoices, newest first, with what each still owes.

        There was no way to ask the office's first question - which invoices are open - so
        this is it: every invoice with its number, client, dates, total and balance, narrowed
        by client, by status, or to the ones that fell due before a day. A draft has not been
        sent and a void invoice asks for nothing, so both are listed only when asked for by
        status.
        """
        clauses: list[str] = []
        parameters: list[object] = []
        if client_code is not None:
            clauses.append("c.code = ?")
            parameters.append(client_code.strip().upper())
        if status is not None:
            if status not in INVOICE_STATUSES:
                raise InputError(
                    "unknown invoice status", status=status, known=list(INVOICE_STATUSES)
                )
            clauses.append("i.status = ?")
            parameters.append(status)
        else:
            clauses.append("i.status NOT IN ('draft','void')")
        if due_before is not None:
            clauses.append("i.due_date < ?")
            parameters.append(parse_date(due_before).isoformat())
        where = "" if not clauses else " WHERE " + " AND ".join(clauses)
        rows = self.database.query_all(
            f"""
            SELECT i.number AS number, c.code AS client, i.status AS status,
                   i.issue_date AS issue_date, i.due_date AS due_date,
                   i.total_cents AS total_cents, i.paid_cents AS paid_cents,
                   i.credited_cents AS credited_cents
            FROM invoices i
            JOIN clients c ON c.id = i.client_id{where}
            ORDER BY i.issue_date DESC, i.number DESC
            """,  # nosec B608 - the clauses are fixed strings, the values are bound
            tuple(parameters),
        )
        return [
            {
                "number": str(row["number"]),
                "client": str(row["client"]),
                "status": str(row["status"]),
                "issue_date": str(row["issue_date"]),
                "due_date": str(row["due_date"]),
                "total_cents": int(str(row["total_cents"])),
                "outstanding_cents": Balance(
                    status=str(row["status"]),
                    total_cents=int(str(row["total_cents"])),
                    paid_cents=int(str(row["paid_cents"])),
                    credited_cents=int(str(row["credited_cents"])),
                ).outstanding_cents,
            }
            for row in rows
        ]

    def get_invoice(self, invoice_id: str) -> Invoice:
        validate_id("inv", invoice_id)
        row = require_found(
            self.database.query_one("SELECT * FROM invoices WHERE id = ?", (invoice_id,)),
            "no such invoice",
            invoice_id=invoice_id,
        )
        return Invoice(
            id=row["id"],
            number=row["number"],
            client_id=row["client_id"],
            status=row["status"],
            issue_date=row["issue_date"],
            due_date=row["due_date"],
            net_cents=int(row["net_cents"]),
            tax_rate_bp=int(row["tax_rate_bp"]),
            tax_cents=int(row["tax_cents"]),
            total_cents=int(row["total_cents"]),
            paid_cents=int(row["paid_cents"]),
            credited_cents=int(row["credited_cents"]),
        )

    def _next_number(self, table: str, prefix: str, issued: date) -> str:
        """The next document number; the sequence itself lives in ``numbering``."""
        number = numbering.next_number(self.database, table=table, issued=issued)
        expected = numbering.PREFIXES[table]
        if prefix != expected:
            raise InputError("a document prefix does not match its table", prefix=prefix)
        return number
