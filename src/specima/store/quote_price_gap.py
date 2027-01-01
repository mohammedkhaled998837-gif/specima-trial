"""Whether the invoice billed what the quote promised.

A quote is the price a client agreed to, and the invoice that follows it is supposed to be that same
number with a date on it. When it is not, the difference is the most expensive kind of mistake the
office makes: the client has a signed offer in their hand and the laboratory has billed something
else, and nobody finds out until the statement goes out.

This reads the invoices that name a quote and compares the two totals, per client, with the
difference in basis points of what was quoted. Billing below the offer reads negative, which is a
concession somebody made without recording it; above reads positive, which is a charge the client
never agreed to. Void and draft invoices are left out, since neither is money the client owes.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import window_rows

BASIS_POINTS = 10_000

GAP_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           sum(i.units) AS quotes,
           coalesce(sum(i.units*q.total_cents), 0) AS quoted_cents,
           coalesce(sum(i.total_cents), 0) AS invoiced_cents
    FROM bill_postings i JOIN invoices source ON source.id=i.id
    JOIN quotes q ON q.id = source.quote_id
    JOIN clients c ON c.id = i.client_id
    WHERE substr(i.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id
    ORDER BY c.code
"""


def quote_price_gap(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the quotes billed, what they promised, what was invoiced and the difference."""
    rows: list[dict[str, Any]] = []
    for row in window_rows(
        database, since=since, until=until, client_code=client_code, sql=GAP_SQL
    ):
        quoted = int(str(row["quoted_cents"] or 0))
        invoiced = int(str(row["invoiced_cents"] or 0))
        entry: dict[str, Any] = {
            "client": str(row["client"]),
            "name": str(row["name"]),
            "quotes": int(str(row["quotes"] or 0)),
            "quoted_cents": quoted,
            "invoiced_cents": invoiced,
            "difference_cents": invoiced - quoted,
        }
        if quoted > 0:
            entry["difference_bp"] = (invoiced - quoted) * BASIS_POINTS // quoted
        rows.append(entry)
    rows.sort(key=lambda item: (int(item["difference_cents"]), str(item["client"])))
    return rows
