"""One line per account: what was billed, what came back, what is owed, what is unapplied.

The office reads a client's story in four reports - revenue, credits, receipts, unapplied money -
and answers the same question four times: where does this account stand. This puts the four figures
on one line per client, on one day, so a balance can be read without joining four tables by hand.

Every figure is read on the report day: invoices issued by then, credits issued by then, money
received by then and not reversed, and the money that no invoice has claimed. The outstanding is the
invoice balances on the day, the same rule `report aging` buckets, so the numbers agree.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of

BALANCE_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           coalesce((SELECT json_extract(a.before_json,'$.status') FROM audit_entries a
             WHERE a.action='client.status' AND a.entity_id=c.id
               AND substr(a.at,1,10)>(SELECT day FROM cutoff)
             ORDER BY a.at,a.rowid LIMIT 1),c.status) AS status,
           coalesce(sum(m.billed),0) AS invoiced_cents,
           coalesce(sum(m.credited),0) AS credited_cents,
           coalesce(sum(m.cash),0) AS received_cents,
           coalesce((SELECT sum(i.total_cents-i.paid_cents-i.credited_cents)
             FROM invoices i WHERE i.client_id=c.id AND i.status IN ('issued','part_paid')),0)
               AS outstanding_cents,
           coalesce(sum(m.cash-m.paid),0) AS unapplied_cents
    FROM clients c LEFT JOIN journal m ON m.client_id=c.id
    WHERE (? IS NULL OR c.id = ?)
    GROUP BY c.id
    ORDER BY outstanding_cents DESC, c.code
"""


def client_balance(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client on one day: invoiced, credited, received, outstanding and unapplied."""
    day = parse_date(at[:10]).isoformat()
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, day, BALANCE_SQL, (client_id, client_id)):
        invoiced = int(str(row["invoiced_cents"] or 0))
        credited = int(str(row["credited_cents"] or 0))
        received = int(str(row["received_cents"] or 0))
        outstanding = int(str(row["outstanding_cents"] or 0))
        unapplied = int(str(row["unapplied_cents"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "status": str(row["status"]),
                "invoiced_cents": invoiced,
                "credited_cents": credited,
                "received_cents": received,
                "outstanding_cents": outstanding,
                "unapplied_cents": unapplied,
                "settled_bp": 0
                if invoiced == 0
                else (invoiced - credited - outstanding) * 10_000 // invoiced,
            }
        )
    return rows
