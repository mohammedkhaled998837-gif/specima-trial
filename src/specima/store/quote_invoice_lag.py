"""How long a client waited between saying yes and being invoiced.

A quote is accepted and then the invoice waits: the work is ordered, the samples arrive, the month
closes, someone remembers. The quote reports time the answer and the billing-lag report times the
work, and neither measures the gap a client actually feels - the days between their yes and the
document that asks to be paid.

Both ends are read from the audit trail, which is the only place either is recorded: `quote.accept`
for the day the client agreed and `invoice.from_quote` for the day the invoice was raised, joined
on the quote number the invoice carries. An accepted quote that has not been invoiced yet is listed
with no invoice, so the quote nobody has billed is a row rather than a missing one.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of

LAG_SQL = """
    SELECT q.number AS quote,
           c.code AS client,
           c.name AS name,
           substr(accepted.at, 1, 10) AS accepted_on,
           i.number AS invoice,
           CASE WHEN i.id IS NULL THEN NULL ELSE substr(i.issue_date, 1, 10) END AS invoiced_on
    FROM quotes q
    JOIN clients c ON c.id = q.client_id
    JOIN audit_entries accepted ON accepted.id = (
        SELECT a2.id FROM audit_entries a2
        WHERE a2.action = 'quote.accept' AND a2.entity_id = q.id
        ORDER BY a2.at LIMIT 1)
    LEFT JOIN audit_entries raised ON raised.id = (
        SELECT a3.id FROM audit_entries a3
        WHERE a3.action = 'invoice.from_quote'
          AND json_extract(a3.after_json, '$.quote') = q.number
        ORDER BY a3.at LIMIT 1)
    LEFT JOIN invoices i ON i.id = raised.entity_id
    WHERE substr(accepted.at, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    ORDER BY accepted.at, q.number
"""


def quote_invoice_lag(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Each accepted quote in the window: the day it was accepted, its invoice, and the wait."""
    start = parse_date(since[:10]).isoformat()
    end = parse_date(until[:10]).isoformat()
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, end, LAG_SQL, (start, end, client_id, client_id)):
        accepted = str(row["accepted_on"])[:10]
        invoiced = "" if row["invoiced_on"] is None else str(row["invoiced_on"])[:10]
        rows.append(
            {
                "quote": str(row["quote"]),
                "client": str(row["client"]),
                "name": str(row["name"]),
                "accepted_on": accepted,
                "invoice": "" if row["invoice"] is None else str(row["invoice"]),
                "invoiced_on": invoiced,
                "days": 0 if not invoiced else (parse_date(invoiced) - parse_date(accepted)).days,
            }
        )
    return rows
