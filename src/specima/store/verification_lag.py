"""Who enters results, and how long they wait for a second pair of eyes.

A result is worth nothing until somebody checks it: the client's report carries verified values
only, and a result sitting unverified holds up the sample, the invoice and the client. The overdue
report says which samples are late; it does not say whose desk they are on.

This reads the results entered in a window, groups them by the person who entered them, and states
how many of that person's results have been checked, how many are still waiting and how long the
checked ones took. The waiting count is the figure to act on: it is one person's queue, and it is
named.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.reports import day_window

LAG_SQL = """
    SELECT r.entered_by AS analyst,
           count(*) AS entered,
           coalesce(sum(CASE WHEN r.verified_at IS NOT NULL THEN 1 ELSE 0 END), 0) AS verified,
           min(CASE WHEN r.verified_at IS NULL THEN r.entered_at END) AS oldest_pending
    FROM results r
    WHERE substr(r.entered_at, 1, 10) BETWEEN ? AND ?
    GROUP BY r.entered_by
    ORDER BY r.entered_by
"""

HOURS_SQL = """
    SELECT r.entered_by AS analyst,
           sum((julianday(r.verified_at) - julianday(r.entered_at)) * 24) AS hours
    FROM results r
    WHERE substr(r.entered_at, 1, 10) BETWEEN ? AND ?
      AND r.verified_at IS NOT NULL
    GROUP BY r.entered_by
"""


def verification_lag(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per analyst: results entered, checked, waiting, and the hours the checked ones took."""
    start, end = day_window(since, until)
    hours = {
        str(row["analyst"]): float(str(row["hours"] or 0))
        for row in database.query_all(HOURS_SQL, (start, end))
    }
    rows: list[dict[str, Any]] = []
    for row in database.query_all(LAG_SQL, (start, end)):
        analyst = str(row["analyst"])
        entered = int(str(row["entered"]))
        verified = int(str(row["verified"]))
        pending_since = row["oldest_pending"]
        rows.append(
            {
                "analyst": analyst,
                "entered": entered,
                "verified": verified,
                "waiting": entered - verified,
                "average_hours": round(hours.get(analyst, 0.0) / verified, 1) if verified else 0.0,
                "oldest_pending_days": (
                    0
                    if pending_since is None
                    else (parse_date(end) - parse_date(str(pending_since)[:10])).days
                ),
            }
        )
    return sorted(rows, key=lambda item: (-int(item["waiting"]), str(item["analyst"])))
