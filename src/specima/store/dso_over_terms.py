"""How many days past the agreed terms each client actually paid.

Days sales outstanding says how long a client took; it does not say whether that was late. A client
on thirty-day terms who pays in thirty-five and a client on sixty-day terms who pays in fifty-five
have the same figure and opposite meanings, and only the terms each account was given separate them.

This reads the invoices cash settled in a window, per client, and states the terms the account works
to, the invoices settled, the mean days it ran past those terms - negative when the account pays
early, which is the reading an account manager wants first - and the worst one. Only cash settles an
invoice: one cleared by a credit note or written off took no payment, and a reversed payment did not
stay.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_filter
from specima.store.money_days import as_of
from specima.store.reports import day_window

OVER_TERMS_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           cast(julianday(i.due_date)-julianday(i.issue_date) AS integer) AS terms_days,
           i.due_date AS due_date,
           max(p.received_on) AS settled_on
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    JOIN payment_allocations a ON a.invoice_id = i.id AND a.reversed_at IS NULL
    JOIN payments p ON p.id = a.payment_id AND p.status <> 'reversed'
    WHERE i.status = 'paid'
      AND i.paid_cents >= i.total_cents
      AND {clauses}
    GROUP BY i.id
    ORDER BY c.code, i.issue_date
"""


def dso_over_terms(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the terms it works to, its settled invoices and the days it ran past them."""
    start, end = day_window(since, until)
    clauses: list[str] = ["1 = 1"]
    parameters: list[object] = []
    client_filter(database, clauses, parameters, client_code)
    sql = OVER_TERMS_SQL.format(clauses=" AND ".join(clauses))
    accounts: dict[str, dict[str, Any]] = {}
    for row in as_of(database, end, sql, tuple(parameters)):  # nosec B608 - clauses are fixed
        settled_on = str(row["settled_on"])[:10]
        if settled_on < start or settled_on > end:
            continue
        over = (parse_date(settled_on) - parse_date(str(row["due_date"])[:10])).days
        entry = accounts.setdefault(
            str(row["client"]),
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "terms_days": int(str(row["terms_days"])),
                "settled": 0,
                "mean_days_over": 0,
                "worst_days": over,
                "_over_total": 0,
            },
        )
        entry["settled"] = int(entry["settled"]) + 1
        entry["_over_total"] = int(entry["_over_total"]) + over
        entry["worst_days"] = max(int(entry["worst_days"]), over)
    rows: list[dict[str, Any]] = []
    for entry in accounts.values():
        settled = int(entry["settled"])
        entry["mean_days_over"] = int(entry["_over_total"]) // settled if settled else 0
        entry.pop("_over_total")
        rows.append(entry)
    rows.sort(key=lambda row: (-int(row["mean_days_over"]), str(row["client"])))
    return rows
