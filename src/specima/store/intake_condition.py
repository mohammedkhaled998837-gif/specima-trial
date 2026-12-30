"""How many samples arrived in a fit state to be tested.

The rejection report covers the samples that were turned away. This covers the rest of the intake:
the samples that were booked in with no temperature written on them, or in a container that arrived
unsealed. Neither stops the work, and both are what the chain of custody is asked about when a
number is challenged, so the client whose samples arrive like that every week is worth a
conversation before it is worth an argument.

Each row is a client over the samples received in the window: how many arrived, how many had no
temperature recorded, how many came unsealed, how many were rejected outright, and the share of the
window's samples that carried either condition, in basis points. The client with the highest share
comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

CONDITION_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(*) AS samples,
           sum(CASE WHEN s.temperature_c IS NULL THEN 1 ELSE 0 END) AS temp_missing,
           sum(CASE WHEN s.sealed = 0 THEN 1 ELSE 0 END) AS unsealed,
           sum(CASE WHEN s.status = 'rejected' THEN 1 ELSE 0 END) AS rejected,
           sum(CASE WHEN s.temperature_c IS NULL OR s.sealed = 0 THEN 1 ELSE 0 END) AS flagged
    FROM samples s
    JOIN clients c ON c.id = s.client_id
    WHERE s.received_at IS NOT NULL
      AND substr(s.received_at, 1, 10) BETWEEN ? AND ?
    GROUP BY c.id
    ORDER BY c.code
"""


def intake_condition(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per client: samples received, the ones missing a temperature or a seal, and the share."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(CONDITION_SQL, (start, end)):
        samples = int(str(row["samples"] or 0))
        flagged = int(str(row["flagged"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "samples": samples,
                "temp_missing": int(str(row["temp_missing"] or 0)),
                "unsealed": int(str(row["unsealed"] or 0)),
                "rejected": int(str(row["rejected"] or 0)),
                "flagged": flagged,
                "flagged_bp": 10_000 * flagged // samples if samples else 0,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["flagged_bp"]), str(item["client"])))
