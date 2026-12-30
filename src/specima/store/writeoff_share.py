"""What share of each account's billing the office gave up on.

A write-off of 4,000 is a different fact on an account billed 40,000 and on one billed 400,000,
and the write-off report lists the amounts without the base they sit on. This reads the money
written off in a window against the money invoiced to the same account in the same window, so one
loses a tenth of everything it is billed is visible as such.

The write-off side is dated by the credit note that cleared the debt, not by the moment the clerk
pressed the key: an invoice written off on the last day of a quarter belongs to that quarter even
when the entry was made a week later. The amount is the credit note that cleared the invoice, which
is the same figure the ledger carries.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import WRITTEN_OFF_IN_WINDOW, window_scope

INVOICED_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           coalesce(sum(i.total_cents), 0) AS invoiced_cents
    FROM invoices i
    JOIN clients c ON c.id = i.client_id
    WHERE i.status IN ('issued', 'part_paid', 'paid')
      AND substr(i.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id
"""

WRITTEN_SQL = f"""
    SELECT c.code AS client,
           c.name AS name,
           count(*) AS writeoffs,
           sum(cn.amount_cents) AS written_cents
    {WRITTEN_OFF_IN_WINDOW}
    WHERE a.action = 'invoice.write_off'
      AND substr(cn.issued_on, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id
"""


def writeoff_share(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client in the window: invoiced, written off, and the written share in basis points."""
    start, end, client_id = window_scope(
        database, since=since, until=until, client_code=client_code
    )
    accounts: dict[str, dict[str, Any]] = {}
    for row in database.query_all(INVOICED_SQL, (start, end, client_id, client_id)):
        accounts[str(row["client"])] = {
            "name": str(row["name"]),
            "invoiced_cents": int(str(row["invoiced_cents"] or 0)),
            "writeoffs": 0,
            "written_cents": 0,
        }
    for row in database.query_all(WRITTEN_SQL, (start, end, client_id, client_id)):
        code = str(row["client"])
        entry = accounts.setdefault(
            code,
            {"name": str(row["name"]), "invoiced_cents": 0, "writeoffs": 0, "written_cents": 0},
        )
        entry["writeoffs"] = int(str(row["writeoffs"]))
        entry["written_cents"] = int(str(row["written_cents"] or 0))
    rows: list[dict[str, Any]] = []
    for code, entry in accounts.items():
        billed = int(entry["invoiced_cents"])
        written = int(entry["written_cents"])
        rows.append(
            {
                "client": code,
                "name": str(entry["name"]),
                "invoiced_cents": billed,
                "writeoffs": int(entry["writeoffs"]),
                "written_cents": written,
                "written_bp": 0 if billed == 0 else written * 10_000 // billed,
            }
        )
    rows.sort(key=lambda row: (-int(row["written_bp"]), str(row["client"])))
    return rows
