"""The quote funnel: what was quoted, what came back accepted, and at what rate.

A quote is the only document that says what the office hoped to earn, and a month of quotes
that nobody accepted is a sales problem the invoice reports cannot show - by the time an
invoice exists the work has been won. This module counts the quotes issued in a period by what
became of them, and the value on each side, so a conversion rate is a figure rather than an
impression.

A draft was never sent, so it is not in the funnel: it is a document still being written.
"""

from typing import Any

from specima.store.base import Database
from specima.store.money_days import as_of
from specima.store.reports import day_window

FUNNEL_SQL = """
    SELECT substr(q.issue_date, 1, 7) AS month,
           count(*) AS sent,
           sum(CASE WHEN q.status = 'accepted' THEN 1 ELSE 0 END) AS accepted,
           sum(CASE WHEN q.status = 'declined' THEN 1 ELSE 0 END) AS declined,
           sum(CASE WHEN q.status = 'expired' THEN 1 ELSE 0 END) AS expired,
           sum(q.total_cents) AS sent_cents,
           sum(CASE WHEN q.status = 'accepted' THEN q.total_cents ELSE 0 END) AS accepted_cents
    FROM quotes q
    WHERE q.issue_date >= ? AND q.issue_date <= ?
      AND q.status <> 'draft'
    GROUP BY month
    ORDER BY month
"""


def quote_funnel(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Quotes issued in the window, month by month, with what became of each month's work."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, end, FUNNEL_SQL, (start, end)):
        sent = int(str(row["sent"]))
        accepted = int(str(row["accepted"]))
        rows.append(
            {
                "month": str(row["month"]),
                "sent": sent,
                "accepted": accepted,
                "declined": int(str(row["declined"])),
                "expired": int(str(row["expired"])),
                "sent_cents": int(str(row["sent_cents"])),
                "accepted_cents": int(str(row["accepted_cents"])),
                "conversion_bp": 0 if sent == 0 else accepted * 10_000 // sent,
            }
        )
    return rows


CLIENT_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(*) AS sent,
           sum(CASE WHEN q.status = 'accepted' THEN 1 ELSE 0 END) AS accepted,
           sum(CASE WHEN q.status = 'declined' THEN 1 ELSE 0 END) AS declined,
           sum(CASE WHEN q.status = 'expired' THEN 1 ELSE 0 END) AS expired,
           sum(q.total_cents) AS sent_cents,
           sum(CASE WHEN q.status = 'accepted' THEN q.total_cents ELSE 0 END) AS accepted_cents
    FROM quotes q
    JOIN clients c ON c.id = q.client_id
    WHERE q.issue_date >= ? AND q.issue_date <= ?
      AND q.status <> 'draft'
    GROUP BY c.id
    ORDER BY accepted_cents DESC, sent DESC, c.code
"""


def quote_conversion(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Quotes issued in the window, per client, with what the account did with them.

    A month-level rate hides the book: an account that accepts everything and one that accepts
    nothing cancel out in the same figure. Read per client, the conversion rate says which account
    is worth quoting again and which one is being quoted out of habit.
    """
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, end, CLIENT_SQL, (start, end)):
        sent = int(str(row["sent"]))
        accepted = int(str(row["accepted"]))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "sent": sent,
                "accepted": accepted,
                "declined": int(str(row["declined"])),
                "expired": int(str(row["expired"])),
                "sent_cents": int(str(row["sent_cents"] or 0)),
                "accepted_cents": int(str(row["accepted_cents"] or 0)),
                "conversion_bp": 0 if sent == 0 else accepted * 10_000 // sent,
            }
        )
    return rows
