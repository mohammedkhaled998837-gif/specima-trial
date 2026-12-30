"""Where a sample's days go between arriving, being tested and being checked.

The turnaround report measures the whole clock and the receipt-lag report measures the courier. The
laboratory's own days are two stretches with different owners: from the sample arriving to its first
result being entered is the bench, and from that entry to the check that signs it off is the
reviewing desk. A client whose samples take six days is a different problem when five of them are
the bench from one when five are the desk, and the mean of the two stages says which.

Each row is one client over the samples received in the window: how many arrived, the mean days on
the bench, the mean days at the desk, the worst run through both, and how many samples are still
waiting for a check. A sample with no result yet has no bench figure and is counted as open, and a
sample with no receipt time is left out because it was never booked in.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

DWELL_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(*) AS samples,
           sum(CASE WHEN first_result IS NOT NULL THEN 1 ELSE 0 END) AS resulted,
           sum(bench_days) AS bench_days,
           sum(CASE WHEN first_result IS NOT NULL THEN 1 ELSE 0 END) AS bench_count,
           sum(CASE WHEN verified_at IS NOT NULL THEN check_days ELSE 0 END) AS check_days,
           sum(CASE WHEN verified_at IS NOT NULL THEN 1 ELSE 0 END) AS check_count,
           max(CASE WHEN verified_at IS NOT NULL THEN bench_days + check_days ELSE NULL END)
             AS worst_days,
           sum(CASE WHEN first_result IS NOT NULL AND verified_at IS NULL THEN 1 ELSE 0 END)
             AS unchecked
    FROM (
        SELECT s.id AS sample_id,
               s.client_id AS client_id,
               min(r.entered_at) AS first_result,
               max(r.verified_at) AS verified_at,
               CASE WHEN min(r.entered_at) IS NULL THEN 0
                    ELSE julianday(substr(min(r.entered_at), 1, 10))
                         - julianday(substr(s.received_at, 1, 10)) END AS bench_days,
               CASE WHEN min(r.entered_at) IS NULL OR max(r.verified_at) IS NULL THEN 0
                    ELSE julianday(substr(max(r.verified_at), 1, 10))
                         - julianday(substr(min(r.entered_at), 1, 10)) END AS check_days
        FROM samples s
        LEFT JOIN sample_tests t ON t.sample_id = s.id
        LEFT JOIN results r ON r.sample_test_id = t.id
        WHERE s.received_at IS NOT NULL
          AND substr(s.received_at, 1, 10) BETWEEN ? AND ?
        GROUP BY s.id
    )
    JOIN clients c ON c.id = client_id
    GROUP BY client_id
    ORDER BY worst_days DESC, c.code
"""


def chain_dwell(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per client: samples received, mean bench and desk days, worst run, and the unchecked ones."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(DWELL_SQL, (start, end)):
        samples = int(str(row["samples"]))
        bench_count = int(str(row["bench_count"] or 0))
        check_count = int(str(row["check_count"] or 0))
        bench = float(str(row["bench_days"] or 0))
        check = float(str(row["check_days"] or 0))
        worst = row["worst_days"]
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "samples": samples,
                "bench_days": round(bench / bench_count, 1) if bench_count else 0.0,
                "check_days": round(check / check_count, 1) if check_count else 0.0,
                "worst_days": round(float(str(worst))) if worst is not None else 0,
                "unchecked": int(str(row["unchecked"] or 0)),
            }
        )
    return rows
