"""Whether the bench spent more of this month down than the same month a year earlier.

An outage is remembered by the instrument that stopped and the week it stopped, so a laboratory
manager reading a window of outages sees the jobs and the days but not the drift. Downtime is also
seasonal: the calibration round and the summer load both land in the same months every year. Read
month by month against the same month a year earlier, the figures say whether keeping the bench
running is getting harder, which is what the maintenance contract is renewed on.

Each row is a month with the instruments that stopped, the jobs they held up, the days lost, the
longest single outage and what it cost, beside the same month a year earlier.
"""

from typing import Any

from specima.store.base import Database
from specima.store.downtime import instrument_downtime
from specima.store.reports import day_window, month_windows, prior_year_window

BASIS_POINTS = 10_000


def _months(database: Database, *, since: str, until: str) -> dict[str, dict[str, int]]:
    totals: dict[str, dict[str, int]] = {}
    for start, end in month_windows(since, until):
        rows = instrument_downtime(database, since=start, until=end)
        totals[start[:7]] = {
            "instruments": len(rows),
            "jobs": sum(int(row["jobs"]) for row in rows),
            "days_down": sum(int(row["days_down"]) for row in rows),
            "longest_days": max((int(row["longest_days"]) for row in rows), default=0),
            "cost_cents": sum(int(row["cost_cents"]) for row in rows),
        }
    return totals


def downtime_pace(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month: the outage figures, and the same month a year earlier."""
    start, end = day_window(since, until)
    current = _months(database, since=start, until=end)
    earlier_since, earlier_until = prior_year_window(start, end)
    earlier = _months(database, since=earlier_since, until=earlier_until)
    rows: list[dict[str, Any]] = []
    for month in sorted(current):
        now = current[month]
        prior_month = f"{int(month[:4]) - 1}{month[4:]}"
        before = earlier.get(prior_month, {})
        entry: dict[str, Any] = {
            "month": month,
            "prior_month": prior_month,
            "instruments": now["instruments"],
            "jobs": now["jobs"],
            "days_down": now["days_down"],
            "longest_days": now["longest_days"],
            "cost_cents": now["cost_cents"],
            "prior_days_down": int(before.get("days_down", 0)),
            "change_days": now["days_down"] - int(before.get("days_down", 0)),
        }
        if entry["prior_days_down"] > 0:
            entry["change_bp"] = entry["change_days"] * BASIS_POINTS // entry["prior_days_down"]
        rows.append(entry)
    return rows
