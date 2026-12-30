"""What each monitoring site was billed, year by year.

A monitoring client is not one account but a set of sites - a borehole, a discharge point, a roof
tank - and each carries its own permit, its own sampling rhythm and its own bill. The site reports
say how each site's samples arrived and whether its results fit the permit; none of them says what
the site is worth, which is the number a renewal conversation starts from.

This reads the invoice lines that came from a sample and attributes them to the site the sample was
taken at, per client and year. A line the laboratory raised without a sample behind it - a callout
charge, a late fee - belongs to the client rather than a site and is not counted here.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import scope_and_rows

SITE_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           st.code AS site,
           st.name AS site_name,
           substr(i.issue_date, 1, 4) AS year,
           count(DISTINCT s.id) AS samples,
           sum(l.amount_cents) AS billed_cents
    FROM invoice_lines l
    JOIN invoices i ON i.id = l.invoice_id
    JOIN clients c ON c.id = i.client_id
    JOIN sample_tests t ON t.id = l.sample_test_id
    JOIN samples s ON s.id = t.sample_id
    JOIN sites st ON st.id = s.site_id
    WHERE i.status IN ('issued', 'part_paid', 'paid')
      AND substr(i.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY st.id, year
    ORDER BY year, billed_cents DESC, st.code
"""


def site_revenue(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client, site and year: the samples billed and what the site was worth."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    for row in database.query_all(SITE_SQL, (start, end, client_id, client_id)):
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "site": str(row["site"]),
                "site_name": str(row["site_name"]),
                "year": str(row["year"]),
                "samples": int(str(row["samples"] or 0)),
                "billed_cents": int(str(row["billed_cents"] or 0)),
            }
        )
    return rows
