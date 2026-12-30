"""Which day of the week the money arrives.

`report receipts-month` says what came in and `report receipts` lists it, and neither says which day
of the week it lands on. The cash desk is staffed by the day, so a fortnight of payments that all
arrive on a Thursday is a Thursday problem: the bank feed is read late, the allocation is done in a
hurry, and the clients who pay on the day nobody is reconciling wait longest for their receipt.

Each row is a day of the week with the payments received on it inside the window, what they came to,
and the day's share of the window's receipts in basis points. A reversed payment is not money and is
left out. Rows come in the order of the week, Sunday first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

WEEKDAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")

RECEIPT_SQL = """
    SELECT strftime('%w', substr(p.received_on, 1, 10)) AS weekday,
           count(*) AS receipts,
           coalesce(sum(p.amount_cents), 0) AS amount_cents
    FROM payments p
    WHERE substr(p.received_on, 1, 10) BETWEEN ? AND ?
      AND p.status <> 'reversed'
    GROUP BY weekday
    ORDER BY weekday
"""


def receipt_weekday(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per weekday: the payments received, what they came to, and the share of the window."""
    start, end = day_window(since, until)
    collected: list[dict[str, Any]] = []
    total = 0
    for row in database.query_all(RECEIPT_SQL, (start, end)):
        amount = int(str(row["amount_cents"] or 0))
        total += amount
        collected.append(
            {
                "weekday": WEEKDAYS[int(str(row["weekday"]))],
                "receipts": int(str(row["receipts"] or 0)),
                "amount_cents": amount,
            }
        )
    rows: list[dict[str, Any]] = []
    for item in collected:
        amount = int(item["amount_cents"])
        rows.append({**item, "share_bp": 10_000 * amount // total if total else 0})
    return rows
