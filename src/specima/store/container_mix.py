"""What the samples arrive in, month by month.

A container is a bottle, a jar or a bag, and the kind decides what the laboratory can still do
with the sample: a container that arrives without a preservative is a sample whose hold window
starts when it was filled, not when it arrived. The intake report counts samples; this counts what
they came in, which is the question the person buying consumables asks and the one that explains a
rejection.

The month is the month the sample was received, and a container on a sample with no receipt date is
not counted: it was registered and never arrived, so it has not been handled yet.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

MIX_SQL = """
    SELECT substr(s.received_at, 1, 7) AS month,
           k.kind AS kind,
           count(*) AS containers,
           sum(CASE WHEN k.preservative IS NULL THEN 1 ELSE 0 END) AS bare,
           count(DISTINCT s.id) AS samples
    FROM containers k
    JOIN samples s ON s.id = k.sample_id
    WHERE s.received_at >= ? AND s.received_at < ?
    GROUP BY month, k.kind
    ORDER BY month, containers DESC, k.kind
"""


def container_mix(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and container kind: the containers, the samples they came on, and the bare ones."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    totals: dict[str, int] = {}
    for row in database.query_all(MIX_SQL, (start, end)):
        month = str(row["month"])
        containers = int(str(row["containers"]))
        totals[month] = totals.get(month, 0) + containers
        rows.append(
            {
                "month": month,
                "kind": str(row["kind"]),
                "containers": containers,
                "samples": int(str(row["samples"])),
                "bare": int(str(row["bare"])),
            }
        )
    for entry in rows:
        total = totals[str(entry["month"])]
        entry["share_bp"] = 0 if total == 0 else int(entry["containers"]) * 10_000 // total
    return rows
