"""The cash book: what came in and what went back out, day by day.

The cash-flow report answers a month; the question the office asks on the morning of a
bank run is about the days - what arrived since the last one, what went back out, and
what the week did to the account. This is that page: one line per day that moved money,
with the day's receipts, the day's refunds and the running figure from the window's
first day.

The running figure starts at zero on that first day. It is not the bank balance: Specima
holds no opening balance, and a report that implied one would be wrong by whatever was in
the account before the window opened.
"""

from __future__ import annotations

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window


def _by_day(
    database: Database, query: str, start: str, end: str, count_name: str
) -> dict[str, tuple[int, int]]:
    """One day's count and total, keyed by the day, for one money table."""
    return {
        str(row["day"]): (int(str(row[count_name])), int(str(row["amount_cents"])))
        for row in database.query_all(query, (start, end))
    }


def cashbook(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Every day in the window that moved money, oldest first, with a running figure.

    A reversed payment is not money and is left out; a refund is money leaving, so it
    comes off the day it left rather than the day the payment arrived. Days with nothing
    on them are not listed - a page of zeros is not a cash book - and both ends of the
    window are included.
    """
    start, end = day_window(since, until)
    received = _by_day(
        database,
        """
        SELECT received_on AS day, count(*) AS payments,
               coalesce(sum(amount_cents), 0) AS amount_cents
        FROM payments
        WHERE status <> 'reversed' AND received_on >= ? AND received_on <= ?
        GROUP BY day
        """,
        start,
        end,
        "payments",
    )
    refunded = _by_day(
        database,
        """
        SELECT refunded_on AS day, count(*) AS refunds,
               coalesce(sum(amount_cents), 0) AS amount_cents
        FROM payment_refunds
        WHERE refunded_on >= ? AND refunded_on <= ?
        GROUP BY day
        """,
        start,
        end,
        "refunds",
    )
    running = 0
    rows: list[dict[str, Any]] = []
    for day in sorted(set(received) | set(refunded)):
        payments, came_in = received.get(day, (0, 0))
        refunds, went_out = refunded.get(day, (0, 0))
        running += came_in - went_out
        rows.append(
            {
                "day": day,
                "payments": payments,
                "received_cents": came_in,
                "refunds": refunds,
                "refunded_cents": went_out,
                "net_cents": came_in - went_out,
                "running_cents": running,
            }
        )
    return rows
