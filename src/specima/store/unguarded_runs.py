"""The completed runs that carried no control at all.

A run is only as good as the controls that gated it: the method's own QC material, measured beside
the samples, is what makes the results defensible. The verdict report counts how those controls came
out, which quietly assumes there was one. A run that finished with no control recorded has no
verdict to count, and its results went out on nothing.

Each row is a method with the runs it completed in the window and how many of them carried no
control result, with the share in basis points. A run still in progress is left out, because its
controls may yet be recorded. The method with the highest share comes first, and the footer adds the
runs across the methods shown.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

RUNS_SQL = """
    WITH finished AS (
        SELECT r.id AS run_id,
               r.method_id AS method_id,
               (SELECT count(*) FROM qc_results q WHERE q.run_id = r.id) AS controls
        FROM runs r
        WHERE r.status = 'completed'
          AND substr(r.created_at, 1, 10) BETWEEN ? AND ?
    )
    SELECT m.code AS method,
           m.name AS name,
           count(*) AS runs,
           sum(CASE WHEN finished.controls = 0 THEN 1 ELSE 0 END) AS unguarded
    FROM finished
    JOIN methods m ON m.id = finished.method_id
    GROUP BY finished.method_id
    ORDER BY m.code
"""


def unguarded_runs(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: the runs completed in the window and the ones with no control recorded."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(RUNS_SQL, (start, end)):
        runs = int(str(row["runs"] or 0))
        unguarded = int(str(row["unguarded"] or 0))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "runs": runs,
                "unguarded": unguarded,
                "unguarded_bp": 10_000 * unguarded // runs if runs else 0,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["unguarded"]), str(item["method"])))
