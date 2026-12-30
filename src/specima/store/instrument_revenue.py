"""What each instrument earns, year by year.

The instrument-cost report says what an instrument costs to keep working; the instrument-load report
says how much work it carried. Neither says what the machine brought in, and that is the other half
of the decision to keep, replace or retire it: a chromatograph that carries four hundred tests a
quarter at a low price and one that carries forty at a high one can cost the same to run and earn
very different money.

Revenue is read the way the invoice reads it. Each line that came from a test is followed back to
the method that produced it and the method to the instrument it runs on, so a line raised without a
test behind it - a callout charge, a late fee - has no instrument and is not counted here. Only
invoices the office actually raised count: a draft is a proposal, a void was never owed.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import scope_and_rows

INSTRUMENT_SQL = """
    SELECT i.code AS instrument,
           i.name AS name,
           substr(inv.issue_date, 1, 4) AS year,
           count(DISTINCT t.id) AS tests,
           sum(l.amount_cents) AS billed_cents
    FROM invoice_lines l
    JOIN invoices inv ON inv.id = l.invoice_id
    JOIN sample_tests t ON t.id = l.sample_test_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    JOIN instruments i ON i.id = m.instrument_id
    WHERE inv.status IN ('issued', 'part_paid', 'paid')
      AND substr(inv.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR inv.client_id = ?)
    GROUP BY i.id, year
    ORDER BY year, billed_cents DESC, i.code
"""


def instrument_revenue(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per instrument and year: the tests billed, what they came to, and the price of one."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    for row in database.query_all(INSTRUMENT_SQL, (start, end, client_id, client_id)):
        tests = int(str(row["tests"] or 0))
        billed = int(str(row["billed_cents"] or 0))
        rows.append(
            {
                "instrument": str(row["instrument"]),
                "name": str(row["name"]),
                "year": str(row["year"]),
                "tests": tests,
                "billed_cents": billed,
                "per_test_cents": 0 if tests == 0 else billed // tests,
            }
        )
    return rows
