"""Whether each client's work is coming back faster or slower than it did last period.

`report tat` measures one window against the target the laboratory set itself, and
`report chain-dwell` splits a window between the bench and the desk. Neither says whether the same
client is being served faster than a month ago, which is the question an account manager is asked
after a complaint: the figure is the same client's mean days, read twice.

Each row is a client with the samples checked off in the window, the mean days from receipt to the
check, the same mean for the window of equal length immediately before, and the change in tenths of
a day. A client with no checked sample in the earlier window shows its whole mean as a change, and
one with none now has nothing to compare and is left out. The client that slowed most comes first.
"""

from datetime import timedelta
from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.reports import day_window

DRIFT_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           sum(CASE WHEN substr(r.verified_at, 1, 10) BETWEEN ? AND ? THEN 1 ELSE 0 END)
             AS now_samples,
           sum(CASE WHEN substr(r.verified_at, 1, 10) BETWEEN ? AND ?
                    THEN julianday(substr(r.verified_at, 1, 10))
                         - julianday(substr(s.received_at, 1, 10)) ELSE 0 END) AS now_days,
           sum(CASE WHEN substr(r.verified_at, 1, 10) BETWEEN ? AND ? THEN 1 ELSE 0 END)
             AS prior_samples,
           sum(CASE WHEN substr(r.verified_at, 1, 10) BETWEEN ? AND ?
                    THEN julianday(substr(r.verified_at, 1, 10))
                         - julianday(substr(s.received_at, 1, 10)) ELSE 0 END) AS prior_days
    FROM results r
    JOIN sample_tests t ON t.id = r.sample_test_id
    JOIN samples s ON s.id = t.sample_id
    JOIN clients c ON c.id = s.client_id
    WHERE r.verified_at IS NOT NULL
      AND s.received_at IS NOT NULL
      AND substr(r.verified_at, 1, 10) BETWEEN ? AND ?
    GROUP BY c.id
    ORDER BY c.code
"""


def client_turnaround_drift(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per client: checked samples and mean days now and in the period before, and the change."""
    start, end = day_window(since, until)
    length = (parse_date(end[:10]) - parse_date(start[:10])).days + 1
    prior_end = (parse_date(start[:10]) - timedelta(days=1)).isoformat()
    prior_start = (parse_date(start[:10]) - timedelta(days=length)).isoformat()
    rows: list[dict[str, Any]] = []
    for row in database.query_all(
        DRIFT_SQL,
        (start, end, start, end, prior_start, prior_end, prior_start, prior_end, prior_start, end),
    ):
        now_samples = int(str(row["now_samples"] or 0))
        prior_samples = int(str(row["prior_samples"] or 0))
        if now_samples == 0:
            continue
        now_mean = float(str(row["now_days"] or 0)) / now_samples
        prior_mean = (
            float(str(row["prior_days"] or 0)) / prior_samples if prior_samples else now_mean
        )
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "samples": now_samples,
                "mean_days": round(now_mean, 1),
                "prior_mean_days": round(prior_mean, 1),
                "change_tenths": round(10 * (now_mean - prior_mean)),
            }
        )
    return sorted(rows, key=lambda item: (-int(item["change_tenths"]), str(item["client"])))
