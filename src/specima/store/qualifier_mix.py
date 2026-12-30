"""How much of what a method reports is a qualifier rather than a number.

A result carries a value and a qualifier, and the qualifier is where a method's limits show up: a
non-detect says the analyte was below what the method can see, an estimate says it was between the
limits, and a rejected one says the reading could not be used. A method whose results are mostly
non-detects is being asked for something it can barely see, and one that keeps estimating is running
close to its lower limit. Either is a conversation with the client about the method, and neither
shows up in a report of values.

Each row is a method with the results recorded in the window, the three qualifiers counted, the
results that needed a dilution, and the non-detect share in basis points so two methods of different
sizes compare. The method with the highest non-detect share comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

MIX_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           count(*) AS results,
           sum(CASE WHEN r.qualifier = 'non_detect' THEN 1 ELSE 0 END) AS non_detect,
           sum(CASE WHEN r.qualifier = 'estimated' THEN 1 ELSE 0 END) AS estimated,
           sum(CASE WHEN r.qualifier = 'rejected' THEN 1 ELSE 0 END) AS rejected,
           sum(CASE WHEN r.dilution_factor > 1 THEN 1 ELSE 0 END) AS diluted
    FROM results r
    JOIN sample_tests t ON t.id = r.sample_test_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE substr(r.entered_at, 1, 10) BETWEEN ? AND ?
    GROUP BY m.id
    ORDER BY m.code
"""


def qualifier_mix(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: results recorded, the qualifiers they carried, and the non-detect share."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(MIX_SQL, (start, end)):
        results = int(str(row["results"] or 0))
        non_detect = int(str(row["non_detect"] or 0))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "results": results,
                "non_detect": non_detect,
                "estimated": int(str(row["estimated"] or 0)),
                "rejected": int(str(row["rejected"] or 0)),
                "diluted": int(str(row["diluted"] or 0)),
                "non_detect_bp": 10_000 * non_detect // results if results else 0,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["non_detect_bp"]), str(item["method"])))
