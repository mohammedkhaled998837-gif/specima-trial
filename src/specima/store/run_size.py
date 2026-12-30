"""How many tests each run carries, and how many runs carry one.

A run is the unit the bench pays for: one instrument session, one set of controls, one analyst's
attention. A method that runs twelve tests at a time spreads that cost over twelve results, and the
same method run one test at a time pays it twelve times over. The count per run is therefore a cost
figure as much as a planning one, and it is invisible in a report of tests or of runs.

Each row is a method with the runs started in the window, the tests those runs carried, the mean
per run, the largest and the smallest, and how many runs carried a single test. The methods with the
most single-test runs come first, because that is where the batching is missing.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

SIZE_SQL = """
    WITH sized AS (
        SELECT r.id AS run_id,
               r.method_id AS method_id,
               count(rt.sample_test_id) AS tests
        FROM runs r
        LEFT JOIN run_tests rt ON rt.run_id = r.id
        WHERE substr(r.created_at, 1, 10) BETWEEN ? AND ?
        GROUP BY r.id
    )
    SELECT m.code AS method,
           m.name AS name,
           count(*) AS runs,
           sum(sized.tests) AS tests,
           max(sized.tests) AS biggest,
           min(sized.tests) AS smallest,
           sum(CASE WHEN sized.tests = 1 THEN 1 ELSE 0 END) AS singles
    FROM sized
    JOIN methods m ON m.id = sized.method_id
    GROUP BY sized.method_id
    ORDER BY m.code
"""


def run_size(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: runs started, tests carried, the mean and the ends, and the single-test runs."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(SIZE_SQL, (start, end)):
        runs = int(str(row["runs"] or 0))
        tests = int(str(row["tests"] or 0))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "runs": runs,
                "tests": tests,
                "mean_tests": round(tests / runs, 1) if runs else 0.0,
                "biggest": int(str(row["biggest"] or 0)),
                "smallest": int(str(row["smallest"] or 0)),
                "singles": int(str(row["singles"] or 0)),
            }
        )
    return sorted(rows, key=lambda item: (-int(item["singles"]), str(item["method"])))
