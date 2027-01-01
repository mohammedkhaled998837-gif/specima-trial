"""What one test on each method was billed at, quarter by quarter.

The catalogue carries a price and each account carries its own negotiated one, so the price a test
was billed at is a fact of the invoice rather than of the price list. Read quarter by quarter it
answers the question a commercial review asks: are we billing the same for the same work as a year
ago, and which method is quietly getting cheaper.

This divides each method's test charges, including rush premiums, by its billed tests.
"""

from typing import Any

from specima.store.base import Database
from specima.store.money_days import as_of
from specima.store.reports import day_window, quarter_of

DRIFT_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           substr(i.issue_date, 1, 4) || '-'
             || printf('%02d', (cast(substr(i.issue_date, 6, 2) AS integer) + 2) / 3 * 3 - 2)
             AS quarter_month,
           sum(l.quantity) AS tests,
           sum(l.amount_cents) AS billed_cents
    FROM invoice_lines l
    JOIN invoices i ON i.id = l.invoice_id
    JOIN sample_tests t ON t.id = l.sample_test_id
    JOIN method_analytes ma ON ma.id = t.method_analyte_id
    JOIN methods m ON m.id = ma.method_id
    WHERE l.kind = 'test'
      AND i.status <> 'void'
      AND substr(i.issue_date, 1, 10) BETWEEN ? AND ?
    GROUP BY m.id, quarter_month
    ORDER BY quarter_month, m.code
"""


def price_drift(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method and quarter: the tests billed and the average price of one of them."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in as_of(database, end, DRIFT_SQL, (start, end)):
        tests = int(str(row["tests"] or 0))
        billed = int(str(row["billed_cents"] or 0))
        rows.append(
            {
                "method": str(row["method"]),
                "name": str(row["name"]),
                "quarter": quarter_of(str(row["quarter_month"])),
                "tests": tests,
                "billed_cents": billed,
                "per_test_cents": billed // tests if tests else 0,
            }
        )
    return rows
