"""What each account was billed with no tax on it.

A zero-rated invoice is legitimate - an exempt supply, an export, a client the law names - and it
is also the easiest place for a rate to be wrong: a client set to no tax by mistake looks exactly
like one that should be, and the return is short by whatever they were billed. The tax reports
group by rate, which shows the laboratory's zero-rated total and never which account it is.

This reads the issued invoices of a window per client and states what was billed with no tax, what
was billed with tax and the zero-rated share in basis points, the largest exposure first, so an
account that is entirely zero-rated is the first row to check.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import ISSUED_IN_WINDOW, window_scope

ZERO_SQL = f"""
    SELECT c.code AS client,
           c.name AS name,
           (SELECT bp.tax_rate_bp FROM bill_postings bp WHERE bp.client_id=c.id
            AND bp.issue_date<=? ORDER BY bp.issue_date DESC,bp.id DESC LIMIT 1)
               AS client_rate_bp,
           sum(i.units) AS invoices,
           sum(i.total_cents) AS invoiced_cents,
           coalesce(sum(CASE WHEN i.tax_rate_bp = 0 THEN i.total_cents ELSE 0 END), 0)
               AS zero_rated_cents,
           coalesce(sum(CASE WHEN i.tax_rate_bp > 0 THEN i.total_cents ELSE 0 END), 0)
               AS taxed_cents
    {ISSUED_IN_WINDOW}
    GROUP BY c.id
    ORDER BY zero_rated_cents DESC, c.code
"""


def zero_rated(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client in the window: what was billed with no tax, with tax, and the zero-rated share."""

    rows: list[dict[str, Any]] = []
    start, end, client_id = window_scope(
        database, since=since, until=until, client_code=client_code
    )
    for row in database.query_all(ZERO_SQL, (end, start, end, client_id, client_id)):
        billed = int(str(row["invoiced_cents"] or 0))
        zero = int(str(row["zero_rated_cents"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "client_rate_bp": int(str(row["client_rate_bp"])),
                "invoices": int(str(row["invoices"])),
                "invoiced_cents": billed,
                "zero_rated_cents": zero,
                "taxed_cents": int(str(row["taxed_cents"] or 0)),
                "zero_rated_bp": 0 if billed == 0 else zero * 10_000 // billed,
            }
        )
    return rows
