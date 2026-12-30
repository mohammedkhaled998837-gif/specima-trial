"""How long a sample takes to reach the laboratory after it was collected.

The turnaround report measures the laboratory's own work: from the sample arriving to the result
leaving. What happens before the sample arrives is somebody else's work - the site's, the courier's
- and it lands on the laboratory's due dates all the same.

Each row is a month of receipt and a client: the samples received, the mean and worst days between
collection and receipt, and how many took longer than the horizon the caller sets. A sample
collected and received on the same day counts as zero days, which is the honest reading of a
courier who did the job.
"""

from datetime import date
from typing import Any

from specima.errors import InputError
from specima.store.base import Database
from specima.store.reports import day_window

LAG_SQL = """
    SELECT substr(s.received_at, 1, 7) AS month,
           c.code AS client,
           c.name AS name,
           count(*) AS samples,
           sum(julianday(substr(s.received_at, 1, 10)) - julianday(s.collected_at)) AS total_days,
           max(julianday(substr(s.received_at, 1, 10)) - julianday(s.collected_at)) AS worst_days,
           sum(CASE WHEN julianday(substr(s.received_at, 1, 10)) - julianday(s.collected_at) > ?
                    THEN 1 ELSE 0 END) AS late
    FROM samples s
    JOIN clients c ON c.id = s.client_id
    WHERE s.received_at >= ? AND s.received_at < ?
    GROUP BY month, c.id
    ORDER BY month, late DESC, worst_days DESC, c.code
"""


def receipt_lag(
    database: Database, *, since: str, until: str, horizon_days: int = 3
) -> list[dict[str, Any]]:
    """Per month and client: samples received, mean and worst days in transit, and the late ones."""
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or horizon_days < 0:
        raise InputError("the horizon must be a whole number of days", days=repr(horizon_days))
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(LAG_SQL, (horizon_days, start, end)):
        samples = int(str(row["samples"]))
        total = float(str(row["total_days"] or 0))
        rows.append(
            {
                "month": str(row["month"]),
                "client": str(row["client"]),
                "name": str(row["name"]),
                "samples": samples,
                "mean_days": round(total / samples, 1) if samples else 0.0,
                "worst_days": round(float(str(row["worst_days"] or 0))),
                "late": int(str(row["late"])),
            }
        )
    return rows


def days_between(collected: str, received: str) -> int:
    """The days between two dates, kept here so a caller can check one sample the same way."""
    return (date.fromisoformat(received[:10]) - date.fromisoformat(collected[:10])).days
