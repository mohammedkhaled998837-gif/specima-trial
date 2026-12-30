"""The tests that fall due while their own instrument is off the bench.

A due date is promised against a bench that works. The maintenance report says which instrument is
out and for how long, and the overdue report says what is late; neither says which promises are
already broken by an outage that has been booked, so the first anyone hears of it is the client
ringing.

This reads the open tests and the maintenance windows of the instrument each one needs, and states
the tests whose due date falls inside an outage or after one that has not ended. The days of outage
inside the promise are what matters: a two-day outage with a due date three days out is a squeeze,
and a fortnight is a promise that cannot be kept.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code

OPEN_TESTS_SQL = """
    SELECT s.code AS sample,
           s.client_id AS client_id,
           m.code AS method,
           a.code AS analyte,
           i.id AS instrument_id,
           i.code AS instrument,
           i.name AS instrument_name,
           t.due_at AS due_at
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN analytes a ON a.id = ma.analyte_id
    JOIN instruments i ON i.id = m.instrument_id
    WHERE t.status NOT IN ('released', 'cancelled')
      AND substr(t.ordered_at, 1, 10) <= ?
      AND substr(t.due_at, 1, 10) > ?
"""

OUTAGES_SQL = """
    SELECT instrument_id, started_on, ended_on
    FROM instrument_maintenance
    WHERE ended_on IS NULL OR substr(ended_on, 1, 10) >= ?
"""


def _overlap_days(start: str, end: str, *, from_day: str, to_day: str) -> int:
    """The days of an outage that fall inside the promise, both ends counted."""
    first = max(parse_date(start), parse_date(from_day))
    last = min(parse_date(end), parse_date(to_day))
    return max(0, (last - first).days + 1)


def outage_clash(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Open tests whose instrument is out inside the promise, the worst squeeze first."""
    day = parse_date(at).isoformat()
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    outages: dict[str, list[tuple[str, str | None]]] = {}
    for row in database.query_all(OUTAGES_SQL, (day,)):
        ended = None if row["ended_on"] is None else str(row["ended_on"])[:10]
        outages.setdefault(str(row["instrument_id"]), []).append(
            (str(row["started_on"])[:10], ended)
        )
    rows: list[dict[str, Any]] = []
    for test in database.query_all(OPEN_TESTS_SQL, (day, day)):
        if client_id is not None and str(test["client_id"]) != client_id:
            continue
        due = str(test["due_at"])[:10]
        for started, ended in outages.get(str(test["instrument_id"]), []):
            finished = ended if ended is not None else due
            days = _overlap_days(started, finished, from_day=day, to_day=due)
            if days == 0:
                continue
            rows.append(
                {
                    "sample": str(test["sample"]),
                    "method": str(test["method"]),
                    "analyte": str(test["analyte"]),
                    "instrument": str(test["instrument"]),
                    "name": str(test["instrument_name"]),
                    "due_at": due,
                    "outage_from": started,
                    "outage_to": ended if ended is not None else "open",
                    "days_in_outage": days,
                    "days_left": (parse_date(due) - parse_date(day)).days,
                }
            )
    return sorted(
        rows,
        key=lambda item: (-int(item["days_in_outage"]), str(item["due_at"]), str(item["sample"])),
    )
