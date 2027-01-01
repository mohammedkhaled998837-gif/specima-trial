"""How long after the invoice the correction arrived.

A credit note is the office admitting something was wrong, and the number that matters is not how
many there were but how long they took: a note issued the day after the invoice is a typo caught in
time, and one issued two months later is a client who has already paid the wrong amount and a
statement that has to be explained.

Each row is one client with the notes issued in a window, the mean days between the invoice it
corrects and the note itself, and the worst one. The invoice's issue date is the clock's start even
when the note corrects a service from an earlier month, because the client's clock started when the
document arrived.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window

AGE_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           n.issued_on AS issued_on,
           i.issue_date AS issue_date
    FROM credit_postings n
    JOIN invoices i ON i.id = n.invoice_id
    JOIN clients c ON c.id = i.client_id
    WHERE substr(n.issued_on, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    ORDER BY c.code, n.issued_on
"""


def credit_note_age(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the notes issued in the window and how long after their invoices they came."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    accounts: dict[str, dict[str, Any]] = {}
    for row in database.query_all(AGE_SQL, (start, end, client_id, client_id)):
        issued = str(row["issued_on"])[:10]
        invoiced = str(row["issue_date"])[:10]
        days = max((parse_date(issued) - parse_date(invoiced)).days, 0)
        entry = accounts.setdefault(
            str(row["client"]),
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "notes": 0,
                "mean_days": 0,
                "worst_days": days,
                "_total": 0,
            },
        )
        entry["notes"] = int(entry["notes"]) + 1
        entry["_total"] = int(entry["_total"]) + days
        entry["worst_days"] = max(int(entry["worst_days"]), days)
    rows: list[dict[str, Any]] = []
    for entry in accounts.values():
        notes = int(entry["notes"])
        entry["mean_days"] = int(entry["_total"]) // notes if notes else 0
        entry.pop("_total")
        rows.append(entry)
    rows.sort(key=lambda row: (-int(row["mean_days"]), str(row["client"])))
    return rows
