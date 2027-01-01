"""How long the work waits before it is billed.

An invoice issued the day the work ends is cash a month earlier than one issued at the end of
the following month, and the difference never shows up in a revenue report: the total is the
same, only later. This module measures the gap per client - the days between the last day of
the period the invoice covers and the day it was issued - so the office can see whose work is
sitting unbilled.

A draft was never sent, so it is not billed yet and it is not in the figure. A negative gap is
not an error: an invoice issued before its period ends is an advance, and it is the one number
that pulls a mean down when the mean is read as a delay.
"""

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_filter
from specima.store.money_days import as_of
from specima.store.reports import day_window

LAG_SQL = """
    WITH lagged AS (
        SELECT c.code AS client, c.name AS name, i.number AS number,
               julianday(i.issue_date) - julianday(i.period_end) AS days
        FROM invoices i
        JOIN clients c ON c.id = i.client_id
        WHERE i.status <> 'draft'
          AND i.issue_date >= ? AND i.issue_date <= ?
          {narrowing}
    ),
    ranked AS (
        SELECT *, row_number() OVER (PARTITION BY client ORDER BY days DESC, number) AS rn
        FROM lagged
    )
    SELECT client, name, count(*) AS invoices,
           CAST(round(avg(days)) AS INTEGER) AS mean_days,
           CAST(max(days) AS INTEGER) AS worst_days,
           max(CASE WHEN rn = 1 THEN number END) AS worst_invoice
    FROM ranked
    GROUP BY client
    ORDER BY worst_days DESC, client
"""


def billing_lag(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: invoices issued in the window, the mean days to bill and the worst one.

    The window is read on the issue date, because that is when the money became owed; the
    period the invoice covers is what the lag is measured against.
    """
    start, end = day_window(since, until)
    clauses: list[str] = []
    parameters: list[object] = []
    client_filter(database, clauses, parameters, client_code)
    narrowing = "" if not clauses else "AND " + " AND ".join(clauses)
    rows = as_of(
        database,
        end,
        LAG_SQL.format(narrowing=narrowing),  # nosec B608 - the clauses are fixed strings
        (start, end, *parameters),
    )
    return [
        {
            "client": str(row["client"]),
            "name": str(row["name"]),
            "invoices": int(str(row["invoices"])),
            "mean_days": int(str(row["mean_days"])),
            "worst_days": int(str(row["worst_days"])),
            "worst_invoice": str(row["worst_invoice"]),
        }
        for row in rows
    ]
