"""How many days each instrument was out of service.

An instrument that is off the bench for a week is a week of work pushed onto the others, and the
maintenance cost report says what the repair cost, not what the outage cost. This module measures
the days: every maintenance record that overlaps the window, clipped to the window, added up per
instrument with the longest single outage.

A record that has not ended is counted to the end of the window, because an instrument that is
still in pieces is still not working. A record that ended before the window or starts after it
contributes nothing.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.reports import day_window

JOBS_SQL = """
    SELECT i.code AS instrument, i.name AS name, m.started_on AS started_on,
           m.ended_on AS ended_on, m.cost_cents AS cost_cents
    FROM instrument_maintenance m
    JOIN instruments i ON i.id = m.instrument_id
    WHERE m.started_on <= ?
      AND (m.ended_on IS NULL OR m.ended_on >= ?)
    ORDER BY i.code, m.started_on
"""


def instrument_downtime(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per instrument: the jobs in the window, the days it was down and the longest outage."""
    start, end = day_window(since, until)
    down: dict[str, dict[str, Any]] = {}
    for row in database.query_all(JOBS_SQL, (end, start)):
        code = str(row["instrument"])
        began = parse_date(str(row["started_on"])[:10])
        closed = row["ended_on"]
        finished = parse_date(str(closed)[:10]) if closed is not None else parse_date(end)
        first = max(began, parse_date(start))
        last = min(finished, parse_date(end))
        days = max(0, (last - first).days + 1)
        entry = down.setdefault(
            code,
            {
                "instrument": code,
                "name": str(row["name"]),
                "jobs": 0,
                "days_down": 0,
                "longest_days": 0,
                "cost_cents": 0,
            },
        )
        entry["jobs"] = int(entry["jobs"]) + 1
        entry["days_down"] = int(entry["days_down"]) + days
        entry["longest_days"] = max(int(entry["longest_days"]), days)
        entry["cost_cents"] = int(entry["cost_cents"]) + int(str(row["cost_cents"]))
    return sorted(
        down.values(), key=lambda item: (-int(item["days_down"]), str(item["instrument"]))
    )
