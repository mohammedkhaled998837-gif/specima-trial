"""The tax charged to each account, quarter by quarter.

A tax return is filed for the laboratory as a whole, but the questions asked of it are per client:
who is exempt, whose rate changed, and which account's tax makes up half the quarter. `report vat`
gives the total per rate and `report tax-quarter` gives the period; neither can answer "how much of
this quarter's tax is one client's", so this reads the issued invoices per account and quarter and
states the taxable base, the tax and the rate that came out of them.

The effective rate is computed from the money rather than taken from the rate column: an account
whose invoices span a rate change has no single stored rate, and the average it actually paid is the
figure a filing is checked against. Drafts and voided invoices carry no tax, so neither is counted.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import window_rows

TAX_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(i.issue_date, 1, 4) || '-Q'
             || ((cast(substr(i.issue_date, 6, 2) AS integer) + 2) / 3) AS quarter,
           sum(i.units) AS invoices,
           sum(i.net_cents) AS taxable_cents,
           sum(i.tax_cents) AS tax_cents
    FROM (SELECT client_id,day AS issue_date,units,net AS net_cents,tax AS tax_cents
          FROM money_movements WHERE kind IN ('invoice','void','credit')) i
    JOIN clients c ON c.id=i.client_id
    WHERE i.issue_date BETWEEN ? AND ? AND (? IS NULL OR c.id=?)
    GROUP BY c.id, quarter
    ORDER BY quarter, tax_cents DESC, c.code
"""


def tax_by_client(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Tax charged per client and quarter inside the window, largest tax first."""

    rows: list[dict[str, Any]] = []
    for row in window_rows(
        database, since=since, until=until, client_code=client_code, sql=TAX_SQL
    ):
        taxable = int(str(row["taxable_cents"] or 0))
        tax = int(str(row["tax_cents"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "quarter": str(row["quarter"]),
                "invoices": int(str(row["invoices"])),
                "taxable_cents": taxable,
                "tax_cents": tax,
                "effective_bp": 0 if taxable == 0 else tax * 10_000 // taxable,
            }
        )
    return rows
