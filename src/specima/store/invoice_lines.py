"""What an invoice actually charged for: its lines, in the order it prints them.

The totals are the figure a client argues about; the lines are the argument. A draft
invoice built from a quote, or from a period of released work, has its lines written at
build time and nothing read them back until now, so the only way to see what a draft
charged for was to open the database.
"""

from __future__ import annotations

from typing import Any

from specima.errors import require_found
from specima.ids import validate_id
from specima.store.base import Database

__all__ = ["lines_for_invoice"]


def lines_for_invoice(database: Database, *, invoice_id: str) -> list[dict[str, Any]]:
    """The lines of one invoice, in position order, with their amounts in cents.

    The amounts are the line's own: an invoice's net is the sum of these, and the tax
    was applied to that sum, so a line cannot be re-derived from the total.
    """
    validate_id("inv", invoice_id)
    require_found(
        database.query_one("SELECT 1 FROM invoices WHERE id = ?", (invoice_id,)),
        "no such invoice",
        invoice_id=invoice_id,
    )
    rows = database.query_all(
        """
        SELECT position, kind, description, quantity, unit_price_cents, amount_cents
        FROM invoice_lines
        WHERE invoice_id = ?
        ORDER BY position
        """,
        (invoice_id,),
    )
    return [
        {
            "position": int(str(row["position"])),
            "kind": row["kind"],
            "description": row["description"],
            "quantity": int(str(row["quantity"])),
            "unit_price_cents": int(str(row["unit_price_cents"])),
            "amount_cents": int(str(row["amount_cents"])),
        }
        for row in rows
    ]
