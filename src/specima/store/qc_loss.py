"""What a run that failed its controls cost, method by method.

A run that fails its QC does not produce a reportable result: the work is repeated, the instrument
time is spent again and the client's due date is bought back with overtime. The QC reports say how
often controls failed; they do not say what the failures were worth, which is the number that
justifies the control material, the calibration and the analyst training in the budget.

The value of a run is the ordered price of the tests it carried, because that is what the laboratory
would have billed had the run stood. A test cancelled from the run was not lost work and is left
out. The failed runs are read as a set of run identifiers before anything is joined to them, so a
run whose two controls both failed carries its tests once and not twice.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database

LOSS_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           count(DISTINCT r.id) AS runs,
           count(DISTINCT rt.sample_test_id) AS tests,
           coalesce(sum(t.price_cents), 0) AS value_cents
    FROM (
        SELECT DISTINCT run_id FROM qc_results WHERE verdict = 'fail'
    ) q
    JOIN runs r ON r.id = q.run_id
    JOIN methods m ON m.id = r.method_id
    JOIN run_tests rt ON rt.run_id = r.id
    JOIN sample_tests t ON t.id = rt.sample_test_id AND t.status <> 'cancelled'
    WHERE substr(r.started_at, 1, 10) BETWEEN ? AND ?
    GROUP BY m.id
    ORDER BY value_cents DESC, m.code
"""


def qc_loss(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method in the window: the failed runs, their tests and what the tests were worth."""
    start = parse_date(since[:10]).isoformat()
    end = parse_date(until[:10]).isoformat()
    rows: list[dict[str, Any]] = []
    for row in database.query_all(LOSS_SQL, (start, end)):
        runs = int(str(row["runs"] or 0))
        value = int(str(row["value_cents"] or 0))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "runs": runs,
                "tests": int(str(row["tests"] or 0)),
                "value_cents": value,
                "per_run_cents": 0 if runs == 0 else value // runs,
            }
        )
    return rows
