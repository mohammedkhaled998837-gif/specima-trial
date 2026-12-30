"""Which methods are taking a bigger share of the bench than they did last period.

`report method-volume` says how many tests each method carried in a window. The number that moves a
rota, a reagent order or a training plan is the change: a method that went from a tenth of the work
to a quarter needs capacity it did not have, and one that halved leaves a bench idle. Read against
the window of the same length immediately before, each method's share can be compared with itself.

Each row is a method with the tests it carried in the window, the tests it carried in the period
before, the two shares in basis points and the change between them, in basis points of the whole. A
method that was not run at all before shows its whole share as growth, and one that is not run now
shows its whole share as a fall. The biggest riser comes first.
"""

from datetime import timedelta
from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.reports import day_window

DRIFT_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           sum(CASE WHEN substr(t.ordered_at, 1, 10) BETWEEN ? AND ? THEN 1 ELSE 0 END) AS now,
           sum(CASE WHEN substr(t.ordered_at, 1, 10) BETWEEN ? AND ? THEN 1 ELSE 0 END) AS before
    FROM sample_tests t
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE substr(t.ordered_at, 1, 10) BETWEEN ? AND ?
    GROUP BY m.id
    ORDER BY m.code
"""


def method_drift(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: the tests now and in the period before, the shares, and the change."""
    start, end = day_window(since, until)
    length = (parse_date(end[:10]) - parse_date(start[:10])).days + 1
    prior_end = (parse_date(start[:10]) - timedelta(days=1)).isoformat()
    prior_start = (parse_date(start[:10]) - timedelta(days=length)).isoformat()
    raw: list[tuple[str, str, int, int]] = []
    for row in database.query_all(
        DRIFT_SQL, (start, end, prior_start, prior_end, prior_start, end)
    ):
        raw.append(
            (
                str(row["method"]),
                str(row["name"]),
                int(str(row["now"] or 0)),
                int(str(row["before"] or 0)),
            )
        )
    now_total = sum(item[2] for item in raw)
    before_total = sum(item[3] for item in raw)
    rows: list[dict[str, Any]] = []
    for method, name, now, before in raw:
        now_bp = 10_000 * now // now_total if now_total else 0
        before_bp = 10_000 * before // before_total if before_total else 0
        rows.append(
            {
                "method": method,
                "name": name,
                "tests": now,
                "prior_tests": before,
                "share_bp": now_bp,
                "prior_share_bp": before_bp,
                "change_bp": now_bp - before_bp,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["change_bp"]), str(item["method"])))
