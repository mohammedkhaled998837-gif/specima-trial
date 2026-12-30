"""How much of the money that came in went back out, per client and month.

A refund is the only way cash leaves after it arrived, and it is the figure an owner asks about
first: a client who pays and is refunded every month is not a client, and a month with refunds far
above its own history is a month where something was charged wrong. The refunds report lists them
one by one; this reads them against the money received in the same month, so a refund of 2,000 on a
client who sent 4,000 reads as half of it.

Both sides are grouped by the month the money moved: receipts by the day they were received and
refunds by the day they were refunded. A reversed payment is not counted as received, because it
never stayed.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import window_scope

RECEIVED_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(p.received_on, 1, 7) AS month,
           coalesce(sum(p.amount_cents), 0) AS received_cents
    FROM payments p
    JOIN clients c ON c.id = p.client_id
    WHERE p.status <> 'reversed'
      AND substr(p.received_on, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id, month
"""

REFUNDED_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(r.refunded_on, 1, 7) AS month,
           count(*) AS refunds,
           sum(r.amount_cents) AS refunded_cents
    FROM payment_refunds r
    JOIN payments p ON p.id = r.payment_id
    JOIN clients c ON c.id = p.client_id
    WHERE substr(r.refunded_on, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id, month
"""


def refund_share(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and month: received, refunded, and the refunded share in basis points."""
    start, end, client_id = window_scope(
        database, since=since, until=until, client_code=client_code
    )
    months: dict[tuple[str, str], dict[str, Any]] = {}
    for row in database.query_all(RECEIVED_SQL, (start, end, client_id, client_id)):
        key = (str(row["client"]), str(row["month"]))
        months[key] = {
            "client": key[0],
            "name": str(row["name"]),
            "month": key[1],
            "received_cents": int(str(row["received_cents"] or 0)),
            "refunds": 0,
            "refunded_cents": 0,
        }
    for row in database.query_all(REFUNDED_SQL, (start, end, client_id, client_id)):
        key = (str(row["client"]), str(row["month"]))
        entry = months.setdefault(
            key,
            {
                "client": key[0],
                "name": str(row["name"]),
                "month": key[1],
                "received_cents": 0,
                "refunds": 0,
                "refunded_cents": 0,
            },
        )
        entry["refunds"] = int(str(row["refunds"]))
        entry["refunded_cents"] = int(str(row["refunded_cents"] or 0))
    rows: list[dict[str, Any]] = []
    for entry in months.values():
        received = int(entry["received_cents"])
        refunded = int(entry["refunded_cents"])
        rows.append({**entry, "refunded_bp": 0 if received == 0 else refunded * 10_000 // received})
    rows.sort(key=lambda row: (str(row["month"]), -int(row["refunded_bp"]), str(row["client"])))
    return rows
