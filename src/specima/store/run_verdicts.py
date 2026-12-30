"""How the controls came out, method by method.

`report qc-loss` prices the runs that failed, and `report qc-chart` shows how far each point sat
from its mean. Neither says how often a method warns: a method whose controls pass every time is
under control, one that warns every other run is drifting and has not failed yet, and the second is
the one to look at before it becomes the first kind of report.

This counts the control verdicts recorded in a window, per method, and states the share that failed
and the share that only warned, in basis points so two methods of different sizes compare.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

VERDICTS_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           count(DISTINCT q.run_id) AS runs,
           count(*) AS controls,
           coalesce(sum(CASE WHEN q.verdict = 'pass' THEN 1 ELSE 0 END), 0) AS passed,
           coalesce(sum(CASE WHEN q.verdict = 'warn' THEN 1 ELSE 0 END), 0) AS warned,
           coalesce(sum(CASE WHEN q.verdict = 'fail' THEN 1 ELSE 0 END), 0) AS failed
    FROM qc_results q
    JOIN method_analytes ma ON ma.id = q.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE substr(q.entered_at, 1, 10) BETWEEN ? AND ?
    GROUP BY m.id
    ORDER BY m.code
"""


def run_verdicts(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: the controls recorded, how they came out, and the shares in basis points."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(VERDICTS_SQL, (start, end)):
        controls = int(str(row["controls"]))
        warned = int(str(row["warned"]))
        failed = int(str(row["failed"]))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "runs": int(str(row["runs"])),
                "controls": controls,
                "passed": int(str(row["passed"])),
                "warned": warned,
                "failed": failed,
                "warn_bp": warned * 10_000 // controls if controls else 0,
                "fail_bp": failed * 10_000 // controls if controls else 0,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["fail_bp"]), -int(item["warn_bp"])))
