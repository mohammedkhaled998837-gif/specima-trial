"""One quote's arithmetic, and what became of it.

A quote is a priced offer: it carries the lines, the price list each line was answered from, the
client's tax rate and a validity window. When the client rings about an offer they were given, the
question is what was quoted, at what price, and until when - and when the offer was accepted, the
next question is which invoice carried it.

Follow the quote's own invoices and tests. Older work without a quote link can
only be matched by account and method-analyte.
"""

from typing import Any

from specima.errors import require_found
from specima.store.base import Database

QUOTE_SQL = """
    SELECT q.id AS id, q.number AS number, q.status AS status, q.issue_date AS issue_date,
           q.valid_until AS valid_until, q.net_cents AS net_cents, q.tax_cents AS tax_cents,
           q.total_cents AS total_cents, q.tax_rate_bp AS tax_rate_bp,
           c.code AS client, c.name AS client_name
    FROM quotes q
    JOIN clients c ON c.id = q.client_id
    WHERE q.number = ?
"""

LINES_SQL = """
    SELECT l.position AS position,
           m.code AS method,
           a.code AS analyte,
           l.description AS description,
           l.quantity AS quantity,
           l.unit_price_cents AS unit_price_cents,
           l.amount_cents AS amount_cents,
           l.price_source AS price_source
    FROM quote_lines l
    JOIN method_analytes ma ON ma.id = l.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN analytes a ON a.id = ma.analyte_id
    WHERE l.quote_id = ?
    ORDER BY l.position
"""

INVOICES_SQL = """
    WITH RECURSIVE offer AS (SELECT id,client_id FROM quotes WHERE id=?),
    documents(id) AS (
        SELECT i.id FROM invoices i JOIN offer q ON i.quote_id=q.id
        UNION
        SELECT w.invoice_id FROM billed_work w
        JOIN sample_tests t ON t.id=w.sample_test_id
        JOIN offer q ON t.quote_id=q.id
        UNION
        SELECT i.id FROM invoices i JOIN documents d ON d.id=i.reissued_from_id
    )
    SELECT i.number, i.status, i.issue_date, i.total_cents
    FROM invoices i JOIN offer q ON i.client_id=q.client_id
    WHERE i.id IN (SELECT id FROM documents) OR (
        NOT EXISTS (SELECT 1 FROM documents)
        AND NOT EXISTS (SELECT 1 FROM sample_tests WHERE quote_id=q.id)
        AND EXISTS (
            SELECT 1 FROM invoice_lines il
            JOIN sample_tests t ON t.id=il.sample_test_id
            JOIN quote_lines l ON l.method_analyte_id=t.method_analyte_id
            WHERE il.invoice_id=i.id AND l.quote_id=q.id AND t.quote_id IS NULL
        )
    )
    ORDER BY i.issue_date, i.number
"""


def quote_explain(database: Database, *, number: str) -> dict[str, Any]:
    """The lines, the arithmetic and the invoices that carried the quoted work."""
    quote = require_found(
        database.query_one(QUOTE_SQL, (number.strip().upper(),)),
        "no such quote",
        number=number,
    )
    quote_id = str(quote["id"])
    lines: list[dict[str, Any]] = [
        {
            "position": int(str(row["position"])),
            "method": str(row["method"]),
            "analyte": str(row["analyte"]),
            "description": str(row["description"]),
            "quantity": int(str(row["quantity"])),
            "unit_price_cents": int(str(row["unit_price_cents"])),
            "amount_cents": int(str(row["amount_cents"])),
            "price_source": str(row["price_source"]),
        }
        for row in database.query_all(LINES_SQL, (quote_id,))
    ]
    invoiced: list[dict[str, Any]] = [
        {
            "number": str(row["number"]),
            "status": str(row["status"]),
            "issue_date": str(row["issue_date"]),
            "total_cents": int(str(row["total_cents"])),
        }
        for row in database.query_all(INVOICES_SQL, (quote_id,))
    ]
    return {
        "number": str(quote["number"]),
        "client": str(quote["client"]),
        "client_name": str(quote["client_name"]),
        "status": str(quote["status"]),
        "issue_date": str(quote["issue_date"]),
        "valid_until": str(quote["valid_until"]),
        "tax_rate_bp": int(str(quote["tax_rate_bp"])),
        "net_cents": int(str(quote["net_cents"])),
        "tax_cents": int(str(quote["tax_cents"])),
        "total_cents": int(str(quote["total_cents"])),
        "lines": lines,
        "invoices": invoiced,
    }
