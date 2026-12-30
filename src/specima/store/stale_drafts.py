"""The drafts and quotes that have been sitting long enough to be a decision.

A draft invoice that nobody issued and a quote that nobody answered are both work that has been
started and left: the laboratory has priced something, and the price is going stale while the client
waits or the period closes. The invoice list and the quote list each show their own side, and
neither says how long a document has been open.

This reads both books and states the ones older than a given age, oldest first, with the days they
have been open. A sent quote is a live offer and counts as open; a draft quote that was never sent
counts too, because a price nobody was given is still work nobody finished.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code

DRAFTS_SQL = """
    SELECT 'invoice' AS kind,
           i.number AS number,
           c.code AS client,
           i.status AS status,
           i.issue_date AS opened_on,
           i.total_cents AS amount_cents
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    WHERE i.status = 'draft'
      AND substr(i.issue_date, 1, 10) <= ?
      AND (? IS NULL OR c.id = ?)
    UNION ALL
    SELECT 'quote' AS kind,
           q.number AS number,
           c.code AS client,
           q.status AS status,
           q.issue_date AS opened_on,
           q.total_cents AS amount_cents
    FROM quotes q
    JOIN clients c ON c.id = q.client_id
    WHERE q.status IN ('draft', 'sent')
      AND substr(q.issue_date, 1, 10) <= ?
      AND (? IS NULL OR c.id = ?)
"""


def stale_drafts(
    database: Database, *, at: str, days: int = 30, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Draft invoices and open quotes older than the age, the oldest first."""
    if isinstance(days, bool) or not isinstance(days, int):
        raise ValueError("the age must be whole days")
    day = parse_date(at)
    cutoff = day.fromordinal(day.toordinal() - max(0, days)).isoformat()
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    params = (cutoff, client_id, client_id, cutoff, client_id, client_id)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(DRAFTS_SQL, params):
        opened = str(row["opened_on"])[:10]
        rows.append(
            {
                "kind": str(row["kind"]),
                "number": str(row["number"]),
                "client": str(row["client"]),
                "status": str(row["status"]),
                "opened_on": opened,
                "days_open": (day - parse_date(opened)).days,
                "amount_cents": int(str(row["amount_cents"])),
            }
        )
    return sorted(rows, key=lambda item: (-int(item["days_open"]), str(item["number"])))
