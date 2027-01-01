"""Credit notes: the money an invoice no longer asks for.

A credit note reduces what a client owes without pretending cash arrived, and it
carries the tax it reverses: the invoice keeps the total it was issued for, so
`total = net + tax` keeps holding and the reduction is written down where an
accountant looks for it.

The balance rule in :mod:`specima.domain.balance` subtracts what is credited here;
the two are tested together, because a credit that the balance does not see is a
client being asked for money they were told they no longer owe.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any

from specima.domain.balance import outstanding_cents, split_tax, status_after_money
from specima.domain.state import advance
from specima.errors import InputError, RuleViolation, StateError, require_found
from specima.ids import new_id, validate_id
from specima.money import apply_basis_points, format_cents_plain, parse_cents
from specima.store.base import Database
from specima.store.billing_contract import Billing
from specima.store.money_days import correction_steps, money_day
from specima.store.validation import require_text

if TYPE_CHECKING:  # the invoice record lives beside the repository that returns it
    from specima.store.billing import Invoice

STATUS_ACTION: dict[str, str] = {"paid": "settle", "part_paid": "part_pay"}


def credit_note(
    payments: Billing,
    *,
    actor: str,
    invoice_id: str,
    amount: str,
    reason: str,
    issued_on: str,
    line_position: int | None = None,
    write_off_note: bool = False,
    discount_bp: int | None = None,
) -> Invoice:
    """Credit part of an open invoice back to the client.

    ``line_position`` names one line of the invoice, for the case a laboratory meets
    most often: one test was not chargeable and the rest of the visit still stands. The
    credit then cannot exceed what that line charged, and the notes on one line cannot
    add up to more than it did, so a line is never credited twice over. Without it the
    credit is against the invoice as a whole, which is what it has always been.

    The credit reduces what the invoice still owes; it does not pretend cash
    arrived and it does not rewrite what the invoice asked for. The total stays
    net plus tax, the credited amount sits in its own column, and the status is
    recomputed from the balance rule, so an invoice credited to nothing is
    settled rather than still showing up as receivable.
    """
    invoice = payments.get_invoice(invoice_id)
    issued = money_day(payments.database, issued_on, "a credit")
    cents = _refuse_what_cannot_be_credited(
        invoice=invoice, amount=amount, steps=correction_steps(payments.database, invoice_id)
    )
    line_id = None
    if line_position is not None:
        line_id = _refuse_what_cannot_be_credited_on_a_line(
            payments, invoice_id=invoice_id, position=line_position, cents=cents
        )
    net, tax = _credit_split(payments, invoice, cents, line_id)
    cents = net + tax
    if cents > invoice.outstanding_cents:
        raise RuleViolation(
            "the credit is larger than the invoice balance. "
            + correction_steps(payments.database, invoice_id)
        )
    number = _write_note(
        payments,
        invoice_id=invoice_id,
        cents=cents,
        reason=reason,
        issued=issued,
        net=net,
        tax=tax,
        line_id=line_id,
        write_off_note=write_off_note,
        discount_bp=discount_bp,
    )
    credited = _rebalance(payments, invoice=invoice, invoice_id=invoice_id, cents=cents)
    payments.audit.record(
        actor=actor,
        action="invoice.credit",
        entity_type="invoice",
        entity_id=invoice_id,
        before={"credited_cents": invoice.credited_cents, "total_cents": invoice.total_cents},
        after={
            "credited_cents": credited,
            "credit_note": number,
            "amount_cents": cents,
            "net_cents": net,
            "tax_cents": tax,
            **({"line_position": line_position} if line_position is not None else {}),
        },
    )
    return payments.get_invoice(invoice_id)


def _refuse_what_cannot_be_credited(*, invoice: Any, amount: str, steps: str) -> int:
    """The amount a credit may take, or the reason it may take nothing.

    Asked in the order that matters: a closed invoice takes no credit whatever the
    amount, and a credit larger than the balance would turn a debt into a refund the
    invoice never promised.
    """
    if invoice.status not in {"issued", "part_paid"}:
        raise StateError("only an open invoice can be credited. " + steps, state=invoice.status)
    cents = parse_cents(amount)
    if cents <= 0:
        raise InputError("a credit must be positive", amount=amount)
    if cents > invoice.outstanding_cents:
        raise RuleViolation(
            "the credit is larger than the invoice balance. " + steps,
            outstanding_cents=invoice.outstanding_cents,
        )
    return cents


def _refuse_what_cannot_be_credited_on_a_line(
    payments: Billing, *, invoice_id: str, position: int, cents: int
) -> str:
    """The line a credit names, or the reason it cannot name it.

    Two things are refused: a position the invoice does not have, and an amount larger
    than the line still has left after the credits already written against it.
    """
    if isinstance(position, bool) or not isinstance(position, int):
        raise InputError("a line position must be a whole number", line_position=position)
    line = require_found(
        payments.database.query_one(
            """
            SELECT id, description, amount_cents
            FROM invoice_lines WHERE invoice_id = ? AND position = ?
            """,
            (invoice_id, position),
        ),
        "no such line on this invoice",
        line_position=position,
    )
    already = payments.database.scalar(
        "SELECT coalesce(sum(net_cents), 0) FROM credit_notes WHERE invoice_line_id = ?",
        (line["id"],),
    )
    left = int(str(line["amount_cents"])) - int(str(already or 0))
    if cents > left:
        raise RuleViolation(
            "the credit is larger than the line",
            line_position=position,
            line_amount_cents=int(str(line["amount_cents"])),
            already_credited_cents=int(str(already or 0)),
            left_cents=left,
        )
    return str(line["id"])


def _credit_split(
    payments: Billing, invoice: Invoice, cents: int, line_id: str | None
) -> tuple[int, int]:
    """Line amounts are net. A final note takes the precise remaining rounding cents."""
    used = payments.database.scalar(
        "SELECT sum(net_cents) FROM credit_notes WHERE invoice_id=?", (invoice.id,)
    )
    left = invoice.net_cents - int(str(used or 0))
    gross = invoice.total_cents - invoice.credited_cents
    if line_id is None:
        if cents == gross:
            return left, gross - left
        net, _ = split_tax(cents, invoice.tax_rate_bp)
        net = min(left, max(net, cents - (gross - left)))
        return net, cents - net
    if cents > left:
        raise RuleViolation("the credit is larger than the remaining net balance")
    tax = gross - left - apply_basis_points(left - cents, invoice.tax_rate_bp)
    return cents, max(0, min(gross - left, tax))


def _write_note(
    payments: Billing,
    *,
    invoice_id: str,
    cents: int,
    reason: str,
    issued: date,
    net: int,
    tax: int,
    line_id: str | None = None,
    write_off_note: bool = False,
    discount_bp: int | None = None,
) -> str:
    """Write the credit note and return its number, its net and its tax.

    The credit is split into net and tax at the invoice's rate, so the tax a credit
    reverses is the tax the invoice charged rather than a rate chosen here.
    """
    number = payments._next_number("credit_notes", "CRN", issued)
    payments.database.execute(
        """
        INSERT INTO credit_notes (
            id, number, invoice_id, reason, amount_cents, net_cents, tax_cents,
            issued_on, created_at, invoice_line_id, write_off, discount_bp
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            new_id("crn", clock=payments.database.clock),
            number,
            invoice_id,
            require_text(reason, "reason"),
            cents,
            net,
            tax,
            issued.isoformat(),
            payments.database.now_text(),
            line_id,
            int(write_off_note),
            discount_bp,
        ),
    )
    return number


def _rebalance(payments: Billing, *, invoice: Any, invoice_id: str, cents: int) -> int:
    """Move the invoice's credited total and its status, and return the new total.

    The status is the balance rule's answer, not a choice made here: an invoice
    credited to nothing is settled, one credited in part stays open for the rest.
    """
    credited = invoice.credited_cents + cents
    target = status_after_money(
        invoice.status,
        total_cents=invoice.total_cents,
        paid_cents=invoice.paid_cents,
        credited_cents=credited,
    )
    status = (
        invoice.status
        if target == invoice.status
        else advance("invoice", invoice.status, STATUS_ACTION[target])
    )
    payments.database.execute(
        "UPDATE invoices SET credited_cents = ?, status = ?, updated_at = ? WHERE id = ?",
        (credited, status, payments.database.now_text(), invoice_id),
    )
    return int(credited)


def credit_notes_for(database: Database, *, invoice_id: str) -> list[dict[str, Any]]:
    """The credit notes issued against one invoice, oldest first.

    They are money documents in their own right: the invoice keeps the total it
    was issued for, so the credits are the only place the reduction is written
    down. Their amounts must add up to the invoice's `credited_cents`, which is
    what the balance rule subtracts.
    """
    validate_id("inv", invoice_id)
    rows = database.query_all(
        """
        SELECT number, amount_cents, net_cents, tax_cents, reason, issued_on
        FROM credit_notes WHERE invoice_id = ? ORDER BY issued_on, number
        """,
        (invoice_id,),
    )
    return [
        {
            "number": row["number"],
            "issued_on": row["issued_on"],
            "amount_cents": int(row["amount_cents"]),
            "net_cents": int(row["net_cents"]),
            "tax_cents": int(row["tax_cents"]),
            "reason": row["reason"],
        }
        for row in rows
    ]


def write_off(
    payments: Billing, *, actor: str, invoice_id: str, reason: str, issued_on: str
) -> Invoice:
    """Clear what an invoice still owes by crediting the whole of it.

    The accounting way to drop a debt: the invoice keeps the total it was issued for, the
    credit note carries the number the auditor asks for, and the status follows the balance
    rule to settled. The amount is the balance as it stands, so a client who paid part of it
    is credited only the rest - a write-off is not a refund of money that arrived.

    The reason is required and is what the credit note prints, because "written off" with no
    explanation is the entry a reviewer cannot judge.
    """
    invoice = payments.get_invoice(invoice_id)
    owed = invoice.outstanding_cents
    if owed <= 0:
        raise RuleViolation(
            "this invoice owes nothing to write off", invoice=invoice.number, status=invoice.status
        )
    credited = credit_note(
        payments,
        actor=actor,
        invoice_id=invoice_id,
        amount=format_cents_plain(owed),
        reason=reason,
        issued_on=issued_on,
        write_off_note=True,
    )
    payments.audit.record(
        actor=actor,
        action="invoice.write_off",
        entity_type="invoice",
        entity_id=invoice_id,
        before={"outstanding_cents": owed, "status": invoice.status},
        after={"outstanding_cents": credited.outstanding_cents, "status": credited.status},
    )
    return credited


def write_off_client(
    billing: Billing,
    *,
    actor: str,
    client_code: str,
    reason: str,
    issued_on: str,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Clear every open invoice of one account, one credit note each.

    An account that goes under is written off as a set, not one invoice at a time: the reason
    is the same for all of them, and a run that stopped halfway would leave a debt nobody is
    chasing any more still counting in the receivables.

    ``dry_run`` shows what would be cleared without writing anything, because the figure is
    usually needed before the decision rather than after. Each invoice is its own transaction,
    so one refusal does not undo the ones already written.
    """

    money_day(billing.database, issued_on, "a write-off")
    rows = billing.database.query_all(
        """
        SELECT i.id AS id, i.number AS number, i.status AS status,
               i.total_cents AS total_cents, i.paid_cents AS paid_cents,
               i.credited_cents AS credited_cents
        FROM invoices i
        JOIN clients c ON c.id = i.client_id
        WHERE c.code = ? AND i.status IN ('issued', 'part_paid')
        ORDER BY i.due_date, i.number
        """,
        (client_code.strip().upper(),),
    )
    cleared: list[dict[str, Any]] = []
    for row in rows:
        owed = outstanding_cents(
            total_cents=int(str(row["total_cents"])),
            paid_cents=int(str(row["paid_cents"])),
            credited_cents=int(str(row["credited_cents"])),
        )
        if owed <= 0:
            continue
        entry: dict[str, Any] = {
            "invoice": str(row["number"]),
            "outstanding_cents": owed,
            "status": "would write off" if dry_run else "written off",
            "note": "",
        }
        if not dry_run:
            try:
                with billing.database.transaction():
                    write_off(
                        billing,
                        actor=actor,
                        invoice_id=str(row["id"]),
                        reason=reason,
                        issued_on=issued_on,
                    )
            except RuleViolation as refused:
                entry["status"] = "refused"
                entry["note"] = str(refused)
        cleared.append(entry)
    return cleared
