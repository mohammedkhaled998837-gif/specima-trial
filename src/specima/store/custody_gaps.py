"""The samples whose chain of custody has no receipt on it.

The chain is what the laboratory stands on when a number is challenged: the sample arrived, somebody
signed for it, and every hand-over after that is written down. A sample can reach a released result
without that first entry - the register writes the sample, the bench runs it, the result is
checked - and the certificate then carries a value whose arrival nobody signed for.

This reads the samples collected in a window and states the ones with no receipt in their chain,
worst first: a released sample with nothing written at all is a different finding from one that has
a custody trail but no receipt in it.
"""

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window

GAPS_SQL = """
    SELECT s.code AS sample,
           c.code AS client,
           s.collected_at AS collected_at,
           s.status AS status,
           count(e.id) AS events,
           coalesce(sum(CASE WHEN e.action = 'received' THEN 1 ELSE 0 END), 0) AS receipts
    FROM samples s
    JOIN clients c ON c.id = s.client_id
    LEFT JOIN custody_events e ON e.sample_id = s.id
    WHERE substr(s.collected_at, 1, 10) BETWEEN ? AND ?
      AND s.status <> 'rejected'
      AND (? IS NULL OR s.client_id = ?)
    GROUP BY s.id
    HAVING receipts = 0
    ORDER BY s.collected_at, s.code
"""


def custody_gaps(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Samples with no receipt on their chain, the released ones first."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(GAPS_SQL, (start, end, client_id, client_id)):
        events = int(str(row["events"]))
        rows.append(
            {
                "sample": str(row["sample"]),
                "client": str(row["client"]),
                "collected_at": str(row["collected_at"]),
                "status": str(row["status"]),
                "events": events,
                "trail": "no custody entry" if events == 0 else f"{events} entries, no receipt",
            }
        )
    return sorted(
        rows, key=lambda item: (str(item["status"]) != "released", str(item["collected_at"]))
    )
