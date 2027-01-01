"""One invoice's arithmetic, in one place.

An invoice is read from four tables: its own header carries net, tax and total, its lines carry what
was charged, the credit notes carry what was taken back, and the allocations carry what the payments
settled. The invoice list shows the balance and the credit list shows the credits, and the question
a client asks on the phone - why is this figure what it is - needs all of them at once.

This reads the four into one answer: the charges, the credits, the payments and the sum that is
left, with each credit and payment named and dated so the answer can be read out loud.
"""

from typing import Any

from specima.domain.balance import Balance
from specima.errors import require_found
from specima.store.base import Database

INVOICE_SQL = """
    SELECT i.id AS id, i.number AS number, i.status AS status, i.issue_date AS issue_date,
           i.due_date AS due_date, i.net_cents AS net_cents, i.tax_cents AS tax_cents,
           i.total_cents AS total_cents, i.paid_cents AS paid_cents, i.tax_rate_bp AS tax_rate_bp,
           c.code AS client, c.name AS client_name
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    WHERE i.number = ? OR i.id=?
"""

LINES_SQL = """
    SELECT position, kind, description, quantity, unit_price_cents, amount_cents
    FROM invoice_lines
    WHERE invoice_id = ?
    ORDER BY position
"""

CREDITS_SQL = """
    SELECT number, issued_on, amount_cents, reason
    FROM credit_notes
    WHERE invoice_id = ?
    ORDER BY issued_on, number
"""

PAYMENTS_SQL = """
    SELECT p.reference AS reference, p.received_on AS received_on, p.method AS method,
           a.amount_cents AS amount_cents
    FROM payment_allocations a
    JOIN payments p ON p.id = a.payment_id
    WHERE a.invoice_id = ? AND a.reversed_at IS NULL
    ORDER BY p.received_on, p.reference
"""


def invoice_explain(database: Database, *, number: str) -> dict[str, Any]:
    """The charges, credits, payments and balance of one invoice."""
    invoice = require_found(
        database.query_one(INVOICE_SQL, (number.strip().upper(), number.strip())),
        "no such invoice",
        number=number,
    )
    invoice_id = str(invoice["id"])
    lines: list[dict[str, Any]] = [
        {
            "position": int(str(row["position"])),
            "kind": str(row["kind"]),
            "description": str(row["description"]),
            "quantity": int(str(row["quantity"])),
            "unit_price_cents": int(str(row["unit_price_cents"])),
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in database.query_all(LINES_SQL, (invoice_id,))
    ]
    credit_rows: list[dict[str, Any]] = [
        {
            "number": str(row["number"]),
            "issued_on": str(row["issued_on"]),
            "amount_cents": int(str(row["amount_cents"])),
            "reason": str(row["reason"]),
        }
        for row in database.query_all(CREDITS_SQL, (invoice_id,))
    ]
    payment_rows: list[dict[str, Any]] = [
        {
            "reference": str(row["reference"]),
            "received_on": str(row["received_on"]),
            "method": str(row["method"]),
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in database.query_all(PAYMENTS_SQL, (invoice_id,))
    ]
    credited = sum(int(entry["amount_cents"]) for entry in credit_rows)
    settled = sum(int(entry["amount_cents"]) for entry in payment_rows)
    total = int(str(invoice["total_cents"]))
    return {
        "number": str(invoice["number"]),
        "client": str(invoice["client"]),
        "client_name": str(invoice["client_name"]),
        "status": str(invoice["status"]),
        "issue_date": str(invoice["issue_date"]),
        "due_date": str(invoice["due_date"]),
        "tax_rate_bp": int(str(invoice["tax_rate_bp"])),
        "net_cents": int(str(invoice["net_cents"])),
        "tax_cents": int(str(invoice["tax_cents"])),
        "total_cents": total,
        "credited_cents": credited,
        "settled_cents": settled,
        "outstanding_cents": Balance(
            total_cents=total,
            paid_cents=settled,
            credited_cents=credited,
            status=str(invoice["status"]),
        ).outstanding_cents,
        "lines": lines,
        "credits": credit_rows,
        "payments": payment_rows,
    }
