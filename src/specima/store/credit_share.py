"""How much of each account's billing came back as a credit note, quarter by quarter.

A credit note is the only way money leaves an invoice after it was raised: a correction, a discount,
a re-test the laboratory agreed to pay for. The credits report lists them one by one and the reasons
report groups them, and neither says what share of an account's quarter came back, which is the
figure that shows a client whose invoices are wrong often enough to cost money.

Both sides are read inside the same window and grouped the same way, so a credit note dated in the
quarter it belongs to is counted there even when the invoice it corrects was raised earlier.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import ISSUED_IN_WINDOW, window_rows

INVOICED_SQL = f"""
    SELECT c.code AS client,
           c.name AS name,
           substr(i.issue_date, 1, 4) || '-Q'
             || ((cast(substr(i.issue_date, 6, 2) AS integer) + 2) / 3) AS quarter,
           sum(i.total_cents) AS invoiced_cents
    {ISSUED_IN_WINDOW}
    GROUP BY c.id, quarter
"""

CREDITED_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(n.issued_on, 1, 4) || '-Q'
             || ((cast(substr(n.issued_on, 6, 2) AS integer) + 2) / 3) AS quarter,
           count(*) AS notes,
           sum(n.amount_cents) AS credited_cents
    FROM credit_postings n
    JOIN invoices i ON i.id = n.invoice_id
    JOIN clients c ON c.id = i.client_id
    WHERE substr(n.issued_on, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id, quarter
"""


def credit_share(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and quarter in the window: invoiced, credited, and the credited share."""
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for row in window_rows(
        database, since=since, until=until, client_code=client_code, sql=INVOICED_SQL
    ):
        key = (str(row["client"]), str(row["quarter"]))
        rows[key] = {
            "client": key[0],
            "name": str(row["name"]),
            "quarter": key[1],
            "invoiced_cents": int(str(row["invoiced_cents"] or 0)),
            "notes": 0,
            "credited_cents": 0,
        }
    for row in window_rows(
        database, since=since, until=until, client_code=client_code, sql=CREDITED_SQL
    ):
        key = (str(row["client"]), str(row["quarter"]))
        entry = rows.setdefault(
            key,
            {
                "client": key[0],
                "name": str(row["name"]),
                "quarter": key[1],
                "invoiced_cents": 0,
                "notes": 0,
                "credited_cents": 0,
            },
        )
        entry["notes"] = int(str(row["notes"]))
        entry["credited_cents"] = int(str(row["credited_cents"] or 0))
    result: list[dict[str, Any]] = []
    for entry in rows.values():
        billed = int(entry["invoiced_cents"])
        credited = int(entry["credited_cents"])
        result.append({**entry, "credited_bp": 0 if billed == 0 else credited * 10_000 // billed})
    result.sort(key=lambda row: (str(row["quarter"]), -int(row["credited_bp"]), str(row["client"])))
    return result
