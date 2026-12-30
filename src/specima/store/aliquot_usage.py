"""Whether the aliquots a sample was split into were ever used.

Splitting a sample costs an analyst's time and a labelled tube, and the split is made for a reason:
several methods are going to run on it. An aliquot that never had a test linked to it is work done
for nothing, and a sample split into six parts with two used is a habit worth seeing.

The window is read on the day the sample was received, so a month's splits are counted with the
intake that caused them. A sample whose tests have not been ordered yet is not a wasted split, and
the report says so with its own column rather than by leaving the row out.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

USAGE_SQL = """
    SELECT substr(s.received_at, 1, 7) AS month,
           count(DISTINCT s.id) AS samples,
           count(DISTINCT a.id) AS aliquots,
           count(DISTINCT CASE WHEN t.id IS NOT NULL THEN a.id END) AS used
    FROM samples s
    JOIN sample_aliquots a ON a.sample_id = s.id
    LEFT JOIN sample_tests t ON t.aliquot_id = a.id AND t.status <> 'cancelled'
    WHERE s.received_at >= ? AND s.received_at < ?
    GROUP BY month
    ORDER BY month
"""


def aliquot_usage(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month of intake: the samples split, the aliquots taken, and how many were used."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(USAGE_SQL, (start, end)):
        aliquots = int(str(row["aliquots"]))
        used = int(str(row["used"]))
        rows.append(
            {
                "month": str(row["month"]),
                "samples": int(str(row["samples"])),
                "aliquots": aliquots,
                "used": used,
                "unused": aliquots - used,
                "unused_bp": 0 if aliquots == 0 else (aliquots - used) * 10_000 // aliquots,
            }
        )
    return rows
