"""Early-settlement discounts: the credit note a client earns for paying early.

A laboratory that offers "two percent off if you pay within ten days" needs the discount to
land in the same place every other reduction lands - a credit note with a number, a reason
and a day - because that is what the invoice, the statement and the tax report all read. A
negative line hidden inside the invoice would not survive any of them.

The percentage is taken from what the invoice still owes on the day, not from its total: a
client who has already paid part of it is not given a discount on money they have already
sent.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from specima.domain.balance import is_open
from specima.errors import InputError, RuleViolation
from specima.money import apply_basis_points, format_cents_plain
from specima.store import credit_notes as credit_notes_store

if TYPE_CHECKING:
    from specima.store.billing import Invoice
    from specima.store.billing_contract import Billing


def apply_discount(
    billing: Billing,
    *,
    actor: str,
    invoice_id: str,
    basis_points: int,
    reason: str,
    issued_on: str,
) -> Invoice:
    """Credit a percentage of what an invoice still owes, as a numbered credit note.

    ``basis_points`` is the percentage in hundredths of a percent - 250 is two and a half
    percent - the same unit the tax rate and the rush surcharge use, so the whole system
    counts percentages one way. A discount of zero is refused rather than recorded as an
    empty note, and one that would credit more than the invoice owes is refused too.
    """
    if isinstance(basis_points, bool) or not isinstance(basis_points, int):
        raise InputError("a discount must be whole basis points", basis_points=basis_points)
    if basis_points <= 0:
        raise InputError("a discount must be positive", basis_points=basis_points)
    if basis_points > 10_000:
        raise InputError("a discount cannot exceed a hundred percent", basis_points=basis_points)
    invoice = billing.get_invoice(invoice_id)
    if not is_open(invoice.status):
        raise RuleViolation(
            "only an open invoice takes a discount",
            invoice=invoice.number,
            status=invoice.status,
        )
    owed = invoice.outstanding_cents
    if owed <= 0:
        raise RuleViolation("this invoice owes nothing to discount", invoice=invoice.number)
    amount = apply_basis_points(owed, basis_points)
    if amount <= 0:
        raise RuleViolation(
            "the discount rounds to nothing at this balance",
            invoice=invoice.number,
            outstanding_cents=owed,
            basis_points=basis_points,
        )
    credited = credit_notes_store.credit_note(
        billing,
        actor=actor,
        invoice_id=invoice_id,
        amount=format_cents_plain(amount),
        reason=reason,
        issued_on=issued_on,
        discount_bp=basis_points,
    )
    billing.audit.record(
        actor=actor,
        action="invoice.discount",
        entity_type="invoice",
        entity_id=invoice_id,
        before={"outstanding_cents": owed, "status": invoice.status},
        after={
            "outstanding_cents": credited.outstanding_cents,
            "status": credited.status,
            "amount_cents": amount,
            "basis_points": basis_points,
        },
    )
    return credited
