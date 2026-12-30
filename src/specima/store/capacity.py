"""How busy the bench is: tests ordered against the hours the laboratory had to run them.

A month with four hundred tests and a month with nine hundred look the same in a volume report if
nobody says how many working days each had, and the question a manager actually asks is whether
the bench is full. This module reads the ordered tests of a window against the working days in it,
per instrument, so a quiet month and a month that was short of capacity stop looking alike.

A test is counted on the day it was ordered. Saturdays are not working days here, and the calendar
is the laboratory's own: a holiday is not modelled because the database has no calendar of them.
"""

from datetime import date
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.reports import day_after, day_window

WORKING_DAYS_SQL = """
    SELECT substr(t.ordered_at, 1, 7) AS month, count(*) AS tests,
           count(DISTINCT substr(t.ordered_at, 1, 10)) AS days_with_work
    FROM sample_tests t
    WHERE t.ordered_at >= ? AND t.ordered_at < ?
      AND t.status <> 'cancelled'
    GROUP BY month
    ORDER BY month
"""


def _working_days(first: str, last: str) -> dict[str, int]:
    """The working days in each month of a window, Saturdays excluded."""
    days: dict[str, int] = {}
    moment = parse_date(first)
    end = parse_date(last)
    while moment <= end:
        month = moment.isoformat()[:7]
        days.setdefault(month, 0)
        if moment.weekday() != 5:
            days[month] += 1
        moment = date.fromordinal(moment.toordinal() + 1)
    return days


def bench_capacity(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month: the tests ordered, the working days and the tests per working day."""
    start, end = day_window(since, until)
    if end < start:
        raise InputError("the window ends before it starts", since=since, until=until)
    working = _working_days(start, end)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(WORKING_DAYS_SQL, (start, day_after(end))):
        month = str(row["month"])
        tests = int(str(row["tests"]))
        available = working.get(month, 0)
        rows.append(
            {
                "month": month,
                "tests": tests,
                "working_days": available,
                "tests_per_day": 0 if available == 0 else tests // available,
                "busy_days": int(str(row["days_with_work"])),
            }
        )
    return rows


LOAD_SQL = """
    SELECT substr(t.ordered_at, 1, 7) AS month,
           coalesce(i.code, '') AS code,
           coalesce(i.name, 'unassigned') AS name,
           count(*) AS tests
    FROM sample_tests t
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    LEFT JOIN instruments i ON i.id = m.instrument_id
    WHERE t.ordered_at >= ? AND t.ordered_at < ?
      AND t.status <> 'cancelled'
    GROUP BY month, i.id
    ORDER BY month, tests DESC, name
"""


def instrument_load(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and instrument: the tests that ran on it and its share of the month.

    A method with no instrument on file is kept as its own row rather than dropped: work that
    nobody can say where it ran is a fact about the catalogue, and hiding it would make the
    shares add to less than the month.
    """
    start, end = day_window(since, until)
    totals: dict[str, int] = {}
    staged: list[dict[str, Any]] = []
    for row in database.query_all(LOAD_SQL, (start, end)):
        month = str(row["month"])
        tests = int(str(row["tests"]))
        totals[month] = totals.get(month, 0) + tests
        staged.append(
            {
                "month": month,
                "instrument": str(row["code"]) or "none",
                "name": str(row["name"]),
                "tests": tests,
            }
        )
    for entry in staged:
        entry["share_bp"] = entry["tests"] * 10_000 // totals[str(entry["month"])]
    return staged
