"""What stops if one instrument stops: the methods that need it and the work already promised.

An instrument is not a machine on its own: it carries a set of methods, and every method that needs
it stops when it does. The load report says how much work each instrument carried and the downtime
report says how long it was out; neither answers the question a planner asks before a repair is
booked - which methods go quiet, and how much promised work is waiting on them.

This reads each instrument, the methods it carries and the open tests on those methods that fall due
in a horizon, with the accounts behind them. An instrument that carries one method and no work is
spare capacity; one that carries four methods and a fortnight of promised work is the reason the
repair is scheduled for a weekend.
"""

from datetime import timedelta
from typing import Any

from specima.clock import parse_date
from specima.store.base import Database

DEPENDENCY_SQL = """
    SELECT i.code AS instrument,
           i.name AS name,
           i.status AS status,
           group_concat(DISTINCT m.code) AS methods,
           count(DISTINCT t.id) AS tests_due,
           count(DISTINCT s.client_id) AS clients
    FROM instruments i
    LEFT JOIN methods m ON m.instrument_id = i.id
    LEFT JOIN method_analytes ma ON ma.method_id = m.id
    LEFT JOIN sample_tests t ON t.method_analyte_id = ma.id
                            AND t.status NOT IN ('released', 'cancelled')
                            AND substr(t.due_at, 1, 10) BETWEEN ? AND ?
    LEFT JOIN samples s ON s.id = t.sample_id
    GROUP BY i.id
    ORDER BY i.code
"""


def instrument_dependency(database: Database, *, at: str, days: int = 14) -> list[dict[str, Any]]:
    """Per instrument: the methods it carries and the work promised on them inside the horizon."""
    day = parse_date(at)
    horizon = (day + timedelta(days=max(0, days))).isoformat()
    rows: list[dict[str, Any]] = []
    for row in database.query_all(DEPENDENCY_SQL, (day.isoformat(), horizon)):
        methods = [] if row["methods"] is None else sorted(set(str(row["methods"]).split(",")))
        rows.append(
            {
                "instrument": str(row["instrument"]),
                "name": str(row["name"]),
                "status": str(row["status"]),
                "methods": len(methods),
                "method_codes": ", ".join(methods[:4]) + (" ..." if len(methods) > 4 else ""),
                "tests_due": int(str(row["tests_due"])),
                "clients": int(str(row["clients"])),
            }
        )
    return sorted(
        rows,
        key=lambda item: (-int(item["tests_due"]), -int(item["methods"]), str(item["instrument"])),
    )
