"""How long a client takes to answer a quote.

The quote funnel says how many quotes are won; it does not say how long the answer took. A client
who answers in two days and one who answers after three weeks look the same in a win rate, and the
second one is the reason the work arrives late or not at all.

A quote's decision date is not a column on the quote: accepting or declining writes an audit entry,
so the date is read from there. A quote with no decision entry is counted as waiting, which keeps
the report honest about the quotes still out rather than quietly dropping them.
"""

from typing import Any

from specima.store.base import Database
from specima.store.money_days import as_of
from specima.store.reports import day_window

RESPONSE_SQL = """
    WITH issued AS (
        SELECT q.id AS id,
               q.client_id AS client_id,
               q.issue_date AS issue_date,
               (SELECT max(a.at) FROM audit_entries a
                WHERE a.entity_id = q.id AND a.action IN ('quote.accept', 'quote.decline')
                AND substr(a.at,1,10)<=(SELECT day FROM cutoff)
               ) AS decided_at
        FROM quotes q
        WHERE q.issue_date >= ? AND q.issue_date <= ?
    ),
    waited AS (
        SELECT client_id,
               decided_at,
               CASE WHEN decided_at IS NULL THEN NULL
                    ELSE julianday(substr(decided_at, 1, 10)) - julianday(issue_date)
               END AS days
        FROM issued
    )
    SELECT c.code AS client,
           c.name AS name,
           sum(CASE WHEN w.decided_at IS NULL THEN 0 ELSE 1 END) AS decided,
           sum(CASE WHEN w.decided_at IS NULL THEN 1 ELSE 0 END) AS waiting,
           coalesce(avg(w.days), 0) AS mean_days,
           coalesce(max(w.days), 0) AS worst_days
    FROM waited w
    JOIN clients c ON c.id = w.client_id
    GROUP BY c.id
    ORDER BY mean_days DESC, decided DESC, c.code
"""


def quote_response(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per client over the quotes issued in the window: decided, waiting, mean and worst days."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, end, RESPONSE_SQL, (start, end)):
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "decided": int(str(row["decided"])),
                "waiting": int(str(row["waiting"])),
                "mean_days": round(float(str(row["mean_days"]))),
                "worst_days": round(float(str(row["worst_days"]))),
            }
        )
    return rows
