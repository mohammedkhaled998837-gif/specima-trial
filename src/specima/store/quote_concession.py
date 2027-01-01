"""What the quotes gave away: quoted value against the catalog price of the same work.

A quote is where a price is actually agreed, and the concession is invisible afterwards: the invoice
is built from the quote, so the office sees what was charged and never what the catalog would have
charged for the same lines. This reads every quote issued in a window against the catalog price of
its own method-analyte pairs, per client, and states the concession in basis points.

Drafts are left out because a draft is a working document, not an offer the client saw. The
concession is positive when the quote came in under the catalog, which is the ordinary case, and
negative when a client was quoted above it.
"""

from typing import Any

from specima.store.base import Database
from specima.store.money_days import as_of
from specima.store.reports import scope_and_rows

CONCESSION_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(DISTINCT q.id) AS quotes,
           count(*) AS lines,
           sum(ma.price_cents * ql.quantity) AS catalog_cents,
           sum(ql.amount_cents) AS quoted_cents
    FROM quotes q
    JOIN clients c ON c.id = q.client_id
    JOIN quote_lines ql ON ql.quote_id = q.id
    JOIN method_analytes ma ON ma.id = ql.method_analyte_id
    WHERE q.status <> 'draft'
      AND substr(q.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id
    ORDER BY (sum(ma.price_cents * ql.quantity) - sum(ql.amount_cents)) * 1.0
             / max(sum(ma.price_cents * ql.quantity), 1) DESC,
             c.code
"""


def quote_concession(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client in the window: quoted value, catalog value, and what was given away."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    for row in as_of(database, end, CONCESSION_SQL, (start, end, client_id, client_id)):
        catalog = int(str(row["catalog_cents"] or 0))
        quoted = int(str(row["quoted_cents"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "quotes": int(str(row["quotes"])),
                "lines": int(str(row["lines"])),
                "catalog_cents": catalog,
                "quoted_cents": quoted,
                "concession_cents": catalog - quoted,
                "concession_bp": 0 if catalog == 0 else (catalog - quoted) * 10_000 // catalog,
            }
        )
    return rows
