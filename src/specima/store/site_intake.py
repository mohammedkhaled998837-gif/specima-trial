"""How each monitoring site's samples arrive: how many, how late, and how many turned away.

The site report counts what the results said; this counts what the intake said. A site whose
samples arrive warm, late and unsealed costs the laboratory a rejection and a phone call every
month, and the two numbers together are what turns that from a complaint into a conversation.

Only samples that name a site are counted: a client who sends everything to the front desk has no
site to compare, and inventing one for them would make the table look complete and mean nothing.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

SITE_SQL = """
    SELECT substr(s.received_at, 1, 7) AS month,
           si.code AS site,
           si.name AS name,
           c.code AS client,
           count(*) AS samples,
           sum(CASE WHEN s.status = 'rejected' THEN 1 ELSE 0 END) AS rejected,
           sum(julianday(substr(s.received_at, 1, 10)) - julianday(s.collected_at)) AS total_days
    FROM samples s
    JOIN sites si ON si.id = s.site_id
    JOIN clients c ON c.id = s.client_id
    WHERE s.received_at >= ? AND s.received_at < ?
    GROUP BY month, si.id
    ORDER BY month, rejected DESC, samples DESC, si.code
"""


def site_intake(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and site: the samples received, the ones rejected, and the days in transit."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(SITE_SQL, (start, end)):
        samples = int(str(row["samples"]))
        rejected = int(str(row["rejected"]))
        total = float(str(row["total_days"] or 0))
        rows.append(
            {
                "month": str(row["month"]),
                "site": str(row["site"]),
                "name": str(row["name"]),
                "client": str(row["client"]),
                "samples": samples,
                "rejected": rejected,
                "rejection_bp": 0 if samples == 0 else rejected * 10_000 // samples,
                "mean_days": round(total / samples, 1) if samples else 0.0,
            }
        )
    return rows
