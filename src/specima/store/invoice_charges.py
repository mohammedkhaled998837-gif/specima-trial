"""Charges a laboratory adds by hand: storage, disposal, travel, a surcharge agreed on the phone.

An invoice built from released work, or from a quote, carries the lines the system could
produce. A real invoice sometimes needs one more: a month of sample storage, a disposal
fee, a courier. Those are charges, not tests, so they land as a `surcharge` line with the
description the office wrote, and the invoice's money is recomputed from its lines rather
than adjusted in place.

Two rules keep the arithmetic sound: a line is only added to a draft, because an issued
invoice is the document the client received, and the tax is recomputed from the new net at
the invoice's own rate, so `net + tax = total` keeps holding.
"""

from __future__ import annotations

from typing import Any

from specima.errors import InputError, RuleViolation, require_found
from specima.ids import new_id, validate_id
from specima.money import apply_basis_points
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.money_days import correction_steps
from specima.store.validation import require_text

__all__ = ["add_charge_line", "remove_line"]


def add_charge_line(
    database: Database,
    *,
    actor: str,
    invoice_id: str,
    description: str,
    amount_cents: int,
    quantity: int = 1,
) -> dict[str, Any]:
    """Add one manual charge to a draft invoice and return its new money.

    The amount is in cents and must be positive: a credit is a credit note, with a number
    of its own, not a negative line hidden inside an invoice.
    """
    validate_id("inv", invoice_id)
    if isinstance(amount_cents, bool) or not isinstance(amount_cents, int):
        raise InputError("a charge must be whole cents", amount_cents=amount_cents)
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        raise InputError("a quantity must be a positive whole number")
    if amount_cents <= 0:
        raise InputError("a charge must be positive", amount_cents=amount_cents)
    invoice = require_found(
        database.query_one(
            "SELECT id, number, status, tax_rate_bp FROM invoices WHERE id = ?",
            (invoice_id,),
        ),
        "no such invoice",
        invoice_id=invoice_id,
    )
    if invoice["status"] != "draft":
        raise RuleViolation(
            "only a draft invoice takes a new line. For a separate bill "
            "repeat invoice add-line with --taxable or --exempt. "
            + correction_steps(database, invoice_id),
            invoice=invoice["number"],
            status=invoice["status"],
        )
    position = database.scalar(
        "SELECT coalesce(max(position), 0) + 1 FROM invoice_lines WHERE invoice_id = ?",
        (invoice_id,),
    )
    net = database.scalar(
        "SELECT coalesce(sum(amount_cents), 0) FROM invoice_lines WHERE invoice_id = ?",
        (invoice_id,),
    )
    unit = amount_cents
    amount_cents *= quantity
    new_net = int(str(net or 0)) + amount_cents
    rate = int(str(invoice["tax_rate_bp"]))
    tax = apply_basis_points(new_net, rate)
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, sample_test_id,
            quantity, unit_price_cents, amount_cents
        ) VALUES (?, ?, ?, 'surcharge', ?, NULL, ?, ?, ?)
        """,
        (
            new_id("inv", clock=database.clock),
            invoice_id,
            int(str(position or 1)),
            require_text(description, "line description"),
            quantity,
            unit,
            amount_cents,
        ),
    )
    database.execute(
        """
        UPDATE invoices
        SET net_cents = ?, tax_cents = ?, total_cents = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_net, tax, new_net + tax, database.now_text(), invoice_id),
    )
    AuditLog(database).record(
        actor=actor,
        action="invoice.add_line",
        entity_type="invoice",
        entity_id=invoice_id,
        after={
            "description": description,
            "amount_cents": amount_cents,
            "net_cents": new_net,
            "tax_cents": tax,
            "total_cents": new_net + tax,
        },
    )
    return {
        "invoice": invoice["number"],
        "net_cents": new_net,
        "tax_cents": tax,
        "total_cents": new_net + tax,
    }


def remove_line(
    database: Database, *, actor: str, invoice_id: str, position: int
) -> dict[str, Any]:
    """Take one line off a draft invoice and recompute its money from what is left.

    The mirror of :func:`add_charge_line`, and it follows the same two rules: only a draft
    is edited, because an issued invoice is the document the client received, and the net,
    the tax and the total are recomputed from the lines that remain rather than adjusted in
    place, so `net + tax = total` keeps holding.

    An invoice cannot be left with no lines at all: a document that charges for nothing is a
    mistake in the record, and the way to withdraw one is `invoice void`, which keeps the
    number and says why.
    """
    validate_id("inv", invoice_id)
    invoice = require_found(
        database.query_one(
            "SELECT id, number, status, tax_rate_bp FROM invoices WHERE id = ?",
            (invoice_id,),
        ),
        "no such invoice",
        invoice_id=invoice_id,
    )
    if invoice["status"] != "draft":
        raise RuleViolation(
            "only a draft invoice loses a line; a credit note reverses an issued one. "
            + correction_steps(database, invoice_id),
            invoice=invoice["number"],
            status=invoice["status"],
        )
    line = require_found(
        database.query_one(
            "SELECT id, description, amount_cents FROM invoice_lines"
            " WHERE invoice_id = ? AND position = ?",
            (invoice_id, position),
        ),
        "no such line on this invoice",
        invoice=invoice["number"],
        position=position,
    )
    remaining = database.scalar(
        "SELECT count(*) FROM invoice_lines WHERE invoice_id = ?", (invoice_id,)
    )
    if int(str(remaining or 0)) <= 1:
        raise RuleViolation(
            "an invoice cannot be left with no lines. "
            f"Add the replacement first with invoice add-line {invoice['number']} "
            "--description TEXT --amount PRICE or void it instead",
            invoice=invoice["number"],
            lines=int(str(remaining or 0)),
        )
    database.execute(
        "DELETE FROM invoice_lines WHERE invoice_id = ? AND position = ?",
        (invoice_id, position),
    )
    net = int(
        str(
            database.scalar(
                "SELECT coalesce(sum(amount_cents), 0) FROM invoice_lines WHERE invoice_id = ?",
                (invoice_id,),
            )
            or 0
        )
    )
    rate = int(str(invoice["tax_rate_bp"]))
    tax = apply_basis_points(net, rate)
    database.execute(
        """
        UPDATE invoices
        SET net_cents = ?, tax_cents = ?, total_cents = ?, updated_at = ?
        WHERE id = ?
        """,
        (net, tax, net + tax, database.now_text(), invoice_id),
    )
    AuditLog(database).record(
        actor=actor,
        action="invoice.remove_line",
        entity_type="invoice",
        entity_id=invoice_id,
        before={
            "position": position,
            "description": str(line["description"]),
            "amount_cents": int(str(line["amount_cents"])),
        },
        after={"net_cents": net, "tax_cents": tax, "total_cents": net + tax},
    )
    return {
        "invoice": invoice["number"],
        "position": position,
        "net_cents": net,
        "tax_cents": tax,
        "total_cents": net + tax,
    }
