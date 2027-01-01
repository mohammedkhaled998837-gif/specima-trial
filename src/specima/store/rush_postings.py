"""Net rush amounts on the dates bills, voids and line credits enter the books."""

from collections.abc import Iterator
from typing import Any

from specima.store.base import Database

# A quantity increase is billed on a supplement. Follow its correction back to
# the test, without treating an unrelated surcharge (such as interest) as rush.
_POSTINGS = """
WITH RECURSIVE supplements(invoice_id, test_id) AS (
    SELECT x.supplement_id, l.sample_test_id
    FROM line_corrections x JOIN invoice_lines l ON l.id=x.line_id
    WHERE x.supplement_id IS NOT NULL AND l.sample_test_id IS NOT NULL
    UNION
    SELECT i.id, s.test_id FROM invoices i JOIN supplements s ON i.reissued_from_id=s.invoice_id
), credits AS (
    SELECT n.invoice_line_id, n.issued_on, n.net_cents,
           sum(n.net_cents) OVER (
               PARTITION BY n.invoice_line_id ORDER BY n.issued_on, n.number
           ) AS credited
    FROM credit_postings n WHERE n.invoice_line_id IS NOT NULL
), movements AS (
    SELECT l.id, b.issue_date AS day, b.units * l.amount_cents AS amount, 0 AS credited
    FROM bill_postings b JOIN invoice_lines l ON l.invoice_id=b.id
    UNION ALL
    SELECT invoice_line_id, issued_on, -net_cents, credited FROM credits
)
SELECT c.code AS client, c.name, p.day, p.amount, p.credited,
       l.kind, l.amount_cents, l.quantity, t.rush, t.price_cents,
       m.code AS method, m.name AS method_name
FROM movements p JOIN invoice_lines l ON l.id=p.id
JOIN invoices i ON i.id=l.invoice_id JOIN clients c ON c.id=i.client_id
LEFT JOIN supplements s ON s.invoice_id=i.id
LEFT JOIN sample_tests t ON t.id=coalesce(l.sample_test_id, s.test_id)
LEFT JOIN method_analytes ma ON ma.id=t.method_analyte_id
LEFT JOIN methods m ON m.id=ma.method_id
WHERE p.day BETWEEN ? AND ? AND (? IS NULL OR c.id=?)
"""


def surcharge_part(row: Any) -> int:
    """Read the premium from the saved line and order, never today's price list."""
    amount = int(row["amount"])
    if row["kind"] == "rush":  # Older files can carry an explicit premium.
        return amount
    if not row["rush"] or row["kind"] not in ("test", "surcharge"):
        return 0
    total = int(row["amount_cents"])
    premium = total - int(row["quantity"]) * int(row["price_cents"])
    if not row["credited"]:
        return premium if amount >= 0 else -premium

    # Round cumulative shares half up, so several partial notes undo exactly
    # the same cents as one full credit. Unassigned credits name no test.
    def share(net: int) -> int:
        return (net * premium + total // 2) // total

    credited = int(row["credited"])
    return share(credited + amount) - share(credited)


def rush_postings(
    database: Database, start: str, end: str, client_id: str | None = None
) -> Iterator[tuple[Any, int]]:
    for row in database.query_all(_POSTINGS, (start, end, client_id, client_id)):
        yield row, surcharge_part(row)
