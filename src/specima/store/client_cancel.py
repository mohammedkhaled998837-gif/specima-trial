"""How much of each client's ordered work gets called off.

`report cancel-reasons` says why work was called off, month by month, and `report capacity` says how
much was ordered. Neither says which account keeps changing its mind, and that is the one the desk
has to price: a client who orders ten tests and calls off four pays for six and costs the laboratory
the handling of ten, so the cancellation rate is part of what their work is worth.

Each row is a client with the tests ordered in the window, the ones that were cancelled, the
cancellation share in basis points, and what the cancelled tests would have been worth at the price
they were ordered at. A client with no order in the window is not listed. The client that called off
the largest share comes first, then the one that cost most.
"""

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window

CANCEL_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(t.id) AS tests,
           sum(CASE WHEN t.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled,
           coalesce(
               sum(CASE WHEN t.status = 'cancelled' THEN t.price_cents ELSE 0 END), 0
           ) AS lost_cents
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    JOIN clients c ON c.id = s.client_id
    WHERE substr(t.ordered_at, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR s.client_id = ?)
    GROUP BY c.id
    ORDER BY c.code
"""


def client_cancel(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the tests ordered, the ones cancelled, the share, and what they were worth."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(CANCEL_SQL, (start, end, client_id, client_id)):
        tests = int(str(row["tests"] or 0))
        cancelled = int(str(row["cancelled"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "tests": tests,
                "cancelled": cancelled,
                "cancel_bp": 10_000 * cancelled // tests if tests else 0,
                "lost_cents": int(str(row["lost_cents"] or 0)),
            }
        )
    return sorted(
        rows,
        key=lambda item: (-int(item["cancel_bp"]), -int(item["lost_cents"]), str(item["client"])),
    )
