"""How the controls came out on each instrument, not each method.

`report run-verdicts` reads the controls method by method, which is the quality manager's view,
and `report instrument-downtime` says when an instrument was out of service. Neither answers the
question a repair is booked on: the same method can be steady on one instrument and failing on
another, and an instrument that warns twice as often as its twin needs a service, not a new
standard deviation.

Each row is an instrument with the controls recorded on its runs in the window, how many passed,
how many warned and how many failed, and the share that did not pass in basis points. A control
recorded on a run with no instrument named cannot be attributed and is left out. The instrument
that failed most comes first, then the one that warned most.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

VERDICT_SQL = """
    SELECT i.code AS instrument,
           i.name AS name,
           count(q.id) AS controls,
           sum(CASE WHEN q.verdict = 'pass' THEN 1 ELSE 0 END) AS passed,
           sum(CASE WHEN q.verdict = 'warn' THEN 1 ELSE 0 END) AS warned,
           sum(CASE WHEN q.verdict = 'fail' THEN 1 ELSE 0 END) AS failed
    FROM qc_results q
    JOIN runs r ON r.id = q.run_id
    JOIN instruments i ON i.id = r.instrument_id
    WHERE substr(r.created_at, 1, 10) BETWEEN ? AND ?
    GROUP BY i.id
    ORDER BY i.code
"""


def instrument_qc(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per instrument: the controls it judged, the verdicts, and the share that did not pass."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(VERDICT_SQL, (start, end)):
        controls = int(str(row["controls"] or 0))
        warned = int(str(row["warned"] or 0))
        failed = int(str(row["failed"] or 0))
        rows.append(
            {
                "instrument": str(row["instrument"]),
                "name": str(row["name"]),
                "controls": controls,
                "passed": int(str(row["passed"] or 0)),
                "warned": warned,
                "failed": failed,
                "off_target_bp": 10_000 * (warned + failed) // controls if controls else 0,
            }
        )
    return sorted(
        rows,
        key=lambda item: (-int(item["failed"]), -int(item["warned"]), str(item["instrument"])),
    )
