"""Billing an accepted quote: the invoice that turns an offer into a charge.

A client accepts a quote and the laboratory bills it before the work is released, which
is how advance payment works in this business. The invoice copies the quote's own prices,
because the offer is what the client agreed to, and it keeps the quote's own tax rate and
totals so the two documents cannot disagree.

Two rules keep it honest:

* only an accepted quote is billed - a draft offer is not a charge and a declined one is
  not either;
* a quote is billed once. The invoice carries the quote's id under a unique index, so a
  second attempt is a refusal from the database as well as from the check above it.
"""

from __future__ import annotations

from datetime import timedelta

from specima.clock import parse_date
from specima.errors import InputError, RuleViolation, require_found
from specima.ids import new_id
from specima.store.audit import AuditLog
from specima.store.base import Database
from specima.store.numbering import next_number

__all__ = ["invoice_from_quote"]


def _due_date(database: Database, *, client_id: str, issued: str) -> str:
    """The day the invoice falls due: the client's own terms, counted from the issue day."""
    row = require_found(
        database.query_one("SELECT payment_terms_days FROM clients WHERE id = ?", (client_id,)),
        "no such client",
        client_id=client_id,
    )
    return (parse_date(issued) + timedelta(days=int(str(row["payment_terms_days"])))).isoformat()


def invoice_from_quote(database: Database, *, actor: str, quote_id: str, issue_date: str) -> str:
    """Draft the invoice for one accepted quote and return its identifier."""
    quote = require_found(
        database.query_one(
            """
            SELECT id, number, client_id, status, issue_date, net_cents, tax_rate_bp,
                   tax_cents, total_cents
            FROM quotes WHERE id = ?
            """,
            (quote_id,),
        ),
        "no such quote",
        quote_id=quote_id,
    )
    if quote["status"] != "accepted":
        raise RuleViolation(
            "only an accepted quote is billed", quote=quote["number"], status=quote["status"]
        )
    issued = parse_date(issue_date).isoformat()
    if issued < str(quote["issue_date"]):
        raise InputError(
            "an invoice cannot be dated before the quote it bills",
            issue_date=issued,
            quote_issue_date=str(quote["issue_date"]),
        )
    carried = database.query_one(
        "SELECT i.number FROM sample_tests t JOIN billed_work w ON w.sample_test_id=t.id "
        "JOIN invoices i ON i.id=w.invoice_id WHERE t.quote_id=? AND i.status<>'void' LIMIT 1",
        (quote_id,),
    )
    if carried is not None:
        raise RuleViolation(f"Work already billed. Check invoice show {carried['number']}.")
    already = database.query_one("SELECT number FROM invoices WHERE quote_id = ?", (quote_id,))
    if already is not None:
        raise RuleViolation(
            "this quote is already billed", quote=quote["number"], invoice=already["number"]
        )
    lines = database.query_all(
        """
        SELECT description, quantity, unit_price_cents, amount_cents
        FROM quote_lines WHERE quote_id = ? ORDER BY position
        """,
        (quote_id,),
    )
    if not lines:
        raise RuleViolation("a quote with no lines cannot be billed", quote=quote["number"])
    invoice_id = new_id("inv", clock=database.clock)
    number = next_number(database, table="invoices", issued=parse_date(issued))
    now = database.now_text()
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at,
            updated_at, quote_id
        ) VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        """,
        (
            invoice_id,
            number,
            quote["client_id"],
            issued,
            issued,
            issued,
            _due_date(database, client_id=str(quote["client_id"]), issued=issued),
            int(str(quote["net_cents"])),
            int(str(quote["tax_rate_bp"])),
            int(str(quote["tax_cents"])),
            int(str(quote["total_cents"])),
            now,
            now,
            quote_id,
        ),
    )
    for position, line in enumerate(lines, start=1):
        database.execute(
            """
            INSERT INTO invoice_lines (
                id, invoice_id, position, kind, description, sample_test_id,
                quantity, unit_price_cents, amount_cents
            ) VALUES (?, ?, ?, 'test', ?, NULL, ?, ?, ?)
            """,
            (
                new_id("inv", clock=database.clock),
                invoice_id,
                position,
                str(line["description"]),
                int(str(line["quantity"])),
                int(str(line["unit_price_cents"])),
                int(str(line["amount_cents"])),
            ),
        )
    AuditLog(database).record(
        actor=actor,
        action="invoice.from_quote",
        entity_type="invoice",
        entity_id=invoice_id,
        after={
            "number": number,
            "quote": str(quote["number"]),
            "total_cents": int(str(quote["total_cents"])),
        },
    )
    return invoice_id
