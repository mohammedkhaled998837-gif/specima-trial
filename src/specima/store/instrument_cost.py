"""What it costs to keep each instrument working, per test it carries.

The maintenance report says what an instrument cost in a window; the instrument-load report says how
much work it carried. Neither divides one by the other, and the division is the only number that
decides whether an instrument earns its place: the same 20,000 of service on a machine running four
hundred tests a quarter is 50 a test, and on one running forty it is 500.

Costs are read by the day the service started and work by the day the run started, both inside the
same window, so a quarter's cost is compared with the quarter's work. An instrument with cost and
no work carries its whole cost as the cost of a test, which is the honest reading: the money was
spent and nothing was carried.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database

COST_SQL = """
    SELECT i.id AS instrument_id,
           i.code AS instrument,
           i.name AS name,
           coalesce(sum(m.cost_cents), 0) AS cost_cents,
           count(m.id) AS services
    FROM instruments i
    LEFT JOIN instrument_maintenance m
      ON m.instrument_id = i.id AND substr(m.started_on, 1, 10) BETWEEN ? AND ?
    GROUP BY i.id
"""

WORK_SQL = """
    SELECT r.instrument_id AS instrument_id, count(rt.sample_test_id) AS tests
    FROM runs r
    JOIN run_tests rt ON rt.run_id = r.id
    WHERE substr(r.started_at, 1, 10) BETWEEN ? AND ?
    GROUP BY r.instrument_id
"""


def instrument_cost(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per instrument in the window: what it cost, what it carried, and the cost of one test."""
    start = parse_date(since[:10]).isoformat()
    end = parse_date(until[:10]).isoformat()
    carried: dict[str, int] = {}
    for row in database.query_all(WORK_SQL, (start, end)):
        carried[str(row["instrument_id"])] = int(str(row["tests"] or 0))
    rows: list[dict[str, Any]] = []
    for row in database.query_all(COST_SQL, (start, end)):
        cost = int(str(row["cost_cents"] or 0))
        tests = carried.get(str(row["instrument_id"]), 0)
        rows.append(
            {
                "instrument": str(row["instrument"]),
                "name": str(row["name"]),
                "services": int(str(row["services"] or 0)),
                "cost_cents": cost,
                "tests": tests,
                "cost_per_test_cents": cost if tests == 0 else cost // tests,
            }
        )
    rows.sort(key=lambda row: (-int(row["cost_per_test_cents"]), str(row["instrument"])))
    return rows
