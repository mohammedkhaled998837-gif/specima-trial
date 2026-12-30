"""Who hands the samples over, and how long they took to get here.

`report receipt-lag` measures the days between collection and receipt per client, which is the
figure the client is shown. The client is not the one carrying the box. Each receipt in the chain of
custody names a counterparty - the courier, the site's own driver, the walk-in client at the counter
- and grouped by that name the same days say which hand-over to chase, and which one never runs
late.

Each row is a counterparty with the receipts it signed, the days from collection to receipt on the
samples it brought, the mean and the worst, and how many of those came in after the horizon the
caller sets. A receipt with no counterparty written on it is grouped under a dash rather than
dropped, because an unsigned hand-over is itself a finding. The slowest mean comes first.
"""

from typing import Any

from specima.errors import InputError
from specima.store.base import Database
from specima.store.reports import day_window

LAG_SQL = """
    SELECT coalesce(e.counterparty, '-') AS counterparty,
           count(DISTINCT e.sample_id) AS samples,
           sum(julianday(substr(e.at, 1, 10)) - julianday(substr(s.collected_at, 1, 10)))
             AS total_days,
           max(julianday(substr(e.at, 1, 10)) - julianday(substr(s.collected_at, 1, 10)))
             AS worst_days,
           sum(CASE WHEN julianday(substr(e.at, 1, 10))
                        - julianday(substr(s.collected_at, 1, 10)) > ?
                    THEN 1 ELSE 0 END) AS late
    FROM custody_events e
    JOIN samples s ON s.id = e.sample_id
    WHERE e.action = 'received'
      AND substr(e.at, 1, 10) BETWEEN ? AND ?
    GROUP BY counterparty
    ORDER BY counterparty
"""


def courier_lag(
    database: Database, *, since: str, until: str, horizon_days: int = 3
) -> list[dict[str, Any]]:
    """Per counterparty: receipts signed, mean and worst days in transit, and the late ones."""
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or horizon_days < 0:
        raise InputError("the horizon must be a whole number of days", days=repr(horizon_days))
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(LAG_SQL, (horizon_days, start, end)):
        samples = int(str(row["samples"]))
        total = float(str(row["total_days"] or 0))
        rows.append(
            {
                "counterparty": str(row["counterparty"]),
                "samples": samples,
                "mean_days": round(total / samples, 1) if samples else 0.0,
                "worst_days": round(float(str(row["worst_days"] or 0))),
                "late": int(str(row["late"] or 0)),
            }
        )
    return sorted(rows, key=lambda item: (-float(item["mean_days"]), str(item["counterparty"])))
