"""How much of a method's hold window the work actually uses.

Every method-analyte carries a hold time: the hours after collection in which the sample is still
sound. The hold reports count the extensions asked for when that time runs out; none of them says
how close the ordinary work runs to the limit, which is the figure that predicts the extension. A
method whose results land on the last day of its hold is one busy week from a queue of requests, and
one that finishes in a third of the window has room to absorb it.

Each row is a method with the results entered in the window, the mean days from collection to entry,
the mean hold the methods allow in days, the share of it used in basis points, and how many results
were entered after the hold had run out. The method running closest to its limit comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

USAGE_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           count(*) AS results,
           sum(julianday(substr(r.entered_at, 1, 10))
               - julianday(substr(s.collected_at, 1, 10))) AS used_days,
           sum(ma.hold_hours) AS hold_hours,
           sum(CASE WHEN julianday(substr(r.entered_at, 1, 10))
                        - julianday(substr(s.collected_at, 1, 10)) > ma.hold_hours / 24.0
                    THEN 1 ELSE 0 END) AS over
    FROM results r
    JOIN sample_tests t ON t.id = r.sample_test_id
    JOIN samples s ON s.id = t.sample_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE substr(r.entered_at, 1, 10) BETWEEN ? AND ?
    GROUP BY m.id
    ORDER BY m.code
"""


def hold_usage(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: the results entered, the days used, the hold allowed, and the share used."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(USAGE_SQL, (start, end)):
        results = int(str(row["results"] or 0))
        used = float(str(row["used_days"] or 0))
        hold_hours = float(str(row["hold_hours"] or 0))
        hold_days = hold_hours / 24.0
        mean_days = used / results if results else 0.0
        mean_hold = hold_days / results if results else 0.0
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "results": results,
                "mean_days": round(mean_days, 1),
                "hold_days": round(mean_hold, 1),
                "used_bp": round(10_000 * mean_days / mean_hold) if mean_hold else 0,
                "over": int(str(row["over"] or 0)),
            }
        )
    return sorted(rows, key=lambda item: (-int(item["used_bp"]), str(item["method"])))
