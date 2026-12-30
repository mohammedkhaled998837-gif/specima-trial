"""The accounts that were stopped, what they still owe, and since when.

Putting a client on hold is a credit stop: no new work, but everything already under way is still
billed. The account list can show the status; it cannot show what the stop was worth, and that is
the number the person who ordered the stop wants at the next review.

The stop date is read from the audit entry the status change wrote, because the client row carries
only the status it holds now. An account stopped before the audit trail began has no date, and the
row says so rather than inventing one.
"""

from typing import Any

from specima.store.base import Database

STOPPED_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           c.status AS status,
           (SELECT max(a.at) FROM audit_entries a
            WHERE a.entity_id = c.id AND a.action = 'client.status'
              AND json_extract(a.after_json, '$.status') = c.status
           ) AS since_at,
           coalesce((SELECT sum(i.total_cents - i.paid_cents - i.credited_cents)
                     FROM invoices i
                     WHERE i.client_id = c.id AND i.status IN ('issued', 'part_paid')), 0)
               AS owed_cents,
           coalesce((SELECT count(*) FROM invoices i
                     WHERE i.client_id = c.id AND i.status IN ('issued', 'part_paid')), 0)
               AS open_invoices
    FROM clients c
    WHERE c.status <> 'active'
    ORDER BY owed_cents DESC, c.code
"""


def stopped_clients(database: Database) -> list[dict[str, Any]]:
    """Every account that is not active, what it still owes, and the day it was stopped."""
    rows: list[dict[str, Any]] = []
    for row in database.query_all(STOPPED_SQL):
        since = str(row["since_at"] or "")
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "status": str(row["status"]),
                "stopped_on": since[:10],
                "open_invoices": int(str(row["open_invoices"])),
                "owed_cents": int(str(row["owed_cents"])),
            }
        )
    return rows
