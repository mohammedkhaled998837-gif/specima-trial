"""How long money sits in the account before anyone applies it to an invoice.

A payment that arrived and has not been applied is money the office cannot see: the client has
paid, the invoice still reads overdue, and the reminder run posts a letter to a client who already
settled. The unapplied report says how much is sitting there; this says how long it sat before
someone allocated it, which is the part the office can fix.

Each row is one client with the payments received in a window, the number that were applied, the
mean days from the day the money arrived to the day it was first allocated, and the worst one. A
payment applied on the day it arrived reads as zero, and a payment nobody has applied is counted
in the window's receipts but not in the mean, because it has no end yet.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of
from specima.store.reports import day_window

LAG_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           p.received_on AS received_on,
           (SELECT min(substr(a.created_at, 1, 10)) FROM payment_allocations a
            WHERE a.payment_id = p.id AND a.reversed_at IS NULL) AS applied_on
    FROM payments p
    JOIN clients c ON c.id = p.client_id
    WHERE p.status <> 'reversed'
      AND substr(p.received_on, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    ORDER BY c.code, p.received_on
"""


def application_lag(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: payments received, how many were applied, and how long the application took."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    accounts: dict[str, dict[str, Any]] = {}
    for row in as_of(database, end, LAG_SQL, (start, end, client_id, client_id)):
        entry = accounts.setdefault(
            str(row["client"]),
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "payments": 0,
                "applied": 0,
                "mean_days": 0,
                "worst_days": 0,
                "_total": 0,
            },
        )
        entry["payments"] = int(entry["payments"]) + 1
        applied_on = "" if row["applied_on"] is None else str(row["applied_on"])[:10]
        if not applied_on:
            continue
        days = max((parse_date(applied_on) - parse_date(str(row["received_on"])[:10])).days, 0)
        entry["applied"] = int(entry["applied"]) + 1
        entry["_total"] = int(entry["_total"]) + days
        entry["worst_days"] = max(int(entry["worst_days"]), days)
    rows: list[dict[str, Any]] = []
    for entry in accounts.values():
        applied = int(entry["applied"])
        entry["mean_days"] = int(entry["_total"]) // applied if applied else 0
        entry.pop("_total")
        rows.append(entry)
    rows.sort(key=lambda row: (-int(row["mean_days"]), str(row["client"])))
    return rows
