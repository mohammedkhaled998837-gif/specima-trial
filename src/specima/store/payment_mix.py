"""How each account pays, quarter by quarter.

The receipts reports say how the laboratory's money arrived in total; none of them says how one
client pays. The difference matters at the counter: an account paying by card costs a fee on every
invoice, one paying by transfer costs nothing, and a change in the mix is a change in what the money
is worth after the bank has taken its share.

Each row is one account, one quarter and one method, with the number of receipts, the money and
the method's share of that account's quarter. A reversed payment is not money that arrived and is
left out.
"""

from collections import defaultdict
from typing import Any

from specima.store.base import Database
from specima.store.reports import scope_and_rows

MIX_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(p.received_on, 1, 4) || '-Q'
             || ((cast(substr(p.received_on, 6, 2) AS integer) + 2) / 3) AS quarter,
           p.method AS method,
           count(*) AS receipts,
           sum(p.amount_cents) AS received_cents
    FROM payments p
    JOIN clients c ON c.id = p.client_id
    WHERE p.status <> 'reversed'
      AND substr(p.received_on, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id, quarter, p.method
    ORDER BY quarter, c.code, received_cents DESC
"""


def payment_mix(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client, quarter and method: receipts, money, and the method's share of the quarter."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    totals: dict[tuple[str, str], int] = defaultdict(int)
    for row in database.query_all(MIX_SQL, (start, end, client_id, client_id)):
        received = int(str(row["received_cents"] or 0))
        key = (str(row["client"]), str(row["quarter"]))
        totals[key] += received
        rows.append(
            {
                "client": key[0],
                "name": str(row["name"]),
                "quarter": key[1],
                "method": str(row["method"]),
                "receipts": int(str(row["receipts"])),
                "received_cents": received,
                "share_bp": 0,
            }
        )
    for entry in rows:
        total = totals[(str(entry["client"]), str(entry["quarter"]))]
        entry["share_bp"] = 0 if total == 0 else int(entry["received_cents"]) * 10_000 // total
    return rows
