"""Which accounts nobody can ring: contacts on file, and whether any of them can be reached.

The contact list is only worth keeping if somebody checks it. An account with no contact at all is
the one where a sample arrives unsealed and the first call goes to the billing inbox; an account
whose only contact has no phone and no email is the same problem with a name attached.

Each row is one client: how many contacts it carries, the name of the one to ring first, whether
any of them has a phone or an email at all, and what the account has been invoiced over its life,
so a gap on a large account reads louder than a gap on a small one.
"""

from typing import Any

from specima.store.base import Database

COVERAGE_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           c.status AS status,
           count(cc.id) AS contacts,
           coalesce(
               sum(CASE WHEN cc.phone IS NOT NULL OR cc.email IS NOT NULL THEN 1 ELSE 0 END), 0
           ) AS reachable,
           coalesce(max(CASE WHEN cc.primary_flag = 1 THEN cc.name END), '') AS first_call,
           coalesce((SELECT sum(i.total_cents) FROM invoices i
                     WHERE i.client_id = c.id AND i.status <> 'draft'), 0) AS invoiced_cents
    FROM clients c
    LEFT JOIN client_contacts cc ON cc.client_id = c.id
    GROUP BY c.id
    ORDER BY contacts, invoiced_cents DESC, c.code
"""


def contact_coverage(database: Database) -> list[dict[str, Any]]:
    """Every client with its contact count, its first-call name and what it has been invoiced."""
    rows: list[dict[str, Any]] = []
    for row in database.query_all(COVERAGE_SQL):
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "status": str(row["status"]),
                "contacts": int(str(row["contacts"])),
                "reachable": int(str(row["reachable"])),
                "first_call": str(row["first_call"]) or "none",
                "invoiced_cents": int(str(row["invoiced_cents"])),
            }
        )
    return rows
