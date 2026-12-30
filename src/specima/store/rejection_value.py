"""What the samples that were turned away were worth.

A rejection costs more than the paperwork: the tests were ordered, the price was agreed, and the
sample arrived unfit - too warm, unsealed, past its hold time. The rejections report counts them and
the reasons report says why, and neither says what the laboratory did not earn, which is the figure
that decides whether a client's intake instructions are worth rewriting.

This reads each client's rejected samples against everything ordered on their samples in the same
month, so a client losing a tenth of their work to rejections stands out. The value is the ordered
price of the tests on the rejected samples, which is the revenue that would have been billed had the
sample been accepted.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import window_rows

REJECTION_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(s.collected_at, 1, 7) AS month,
           count(DISTINCT s.id) AS samples,
           count(DISTINCT CASE WHEN s.status = 'rejected' THEN s.id END) AS rejected_samples,
           coalesce(sum(CASE WHEN s.status = 'rejected' AND t.status <> 'cancelled'
                             THEN t.price_cents ELSE 0 END), 0) AS lost_cents,
           coalesce(sum(CASE WHEN t.status <> 'cancelled' THEN t.price_cents ELSE 0 END), 0)
               AS ordered_cents
    FROM samples s
    JOIN clients c ON c.id = s.client_id
    LEFT JOIN sample_tests t ON t.sample_id = s.id
    WHERE substr(s.collected_at, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id, month
    ORDER BY month, lost_cents DESC, c.code
"""


def rejection_value(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and month: rejected samples, the value they carried, and its share of the work."""

    rows: list[dict[str, Any]] = []
    for row in window_rows(
        database, since=since, until=until, client_code=client_code, sql=REJECTION_SQL
    ):
        ordered = int(str(row["ordered_cents"] or 0))
        lost = int(str(row["lost_cents"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "month": str(row["month"]),
                "samples": int(str(row["samples"] or 0)),
                "rejected_samples": int(str(row["rejected_samples"] or 0)),
                "lost_cents": lost,
                "ordered_cents": ordered,
                "lost_bp": 0 if ordered == 0 else lost * 10_000 // ordered,
            }
        )
    return rows
