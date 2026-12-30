"""Which analytes the bench actually measures, and which carry the billing.

`report matrix-mix` says what kind of sample came in and `report method-volume` says which methods
ran. Neither says which analyte the work was about, and that is the list a laboratory orders its
reagents against: one nitrate determination a week is a different purchase from two hundred, and the
same method can carry both.

Each row is an analyte over the tests ordered in the window, with the method it was ordered on, the
tests, the samples behind them, what those tests were billed at, and the analyte's share of the
window's test billing in basis points. Billing counts the test lines of invoices that were not
voided, so a credit or a rush premium is not part of it. The analyte that earned most comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

ANALYTE_SQL = """
    WITH ordered AS (
        SELECT t.id AS test_id,
               a.code AS analyte,
               a.name AS name,
               m.code AS method,
               t.sample_id AS sample_id
        FROM sample_tests t
        JOIN method_analytes ma ON ma.id = t.method_analyte_id
        JOIN analytes a ON a.id = ma.analyte_id
        JOIN methods m ON m.id = ma.method_id
        WHERE substr(t.ordered_at, 1, 10) BETWEEN ? AND ?
    ),
    counted AS (
        SELECT analyte, name, method,
               count(test_id) AS tests,
               count(DISTINCT sample_id) AS samples
        FROM ordered
        GROUP BY analyte, name, method
    ),
    billed AS (
        SELECT o.analyte AS analyte, o.method AS method, sum(l.amount_cents) AS billed_cents
        FROM ordered o
        JOIN invoice_lines l ON l.sample_test_id = o.test_id
        JOIN invoices v ON v.id = l.invoice_id
        WHERE l.kind = 'test' AND v.status <> 'void'
        GROUP BY o.analyte, o.method
    )
    SELECT counted.analyte AS analyte,
           counted.name AS name,
           counted.method AS method,
           counted.tests AS tests,
           counted.samples AS samples,
           coalesce(billed.billed_cents, 0) AS billed_cents
    FROM counted
    LEFT JOIN billed ON billed.analyte = counted.analyte AND billed.method = counted.method
    ORDER BY counted.analyte, counted.method
"""


def analyte_mix(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per analyte and method: the tests ordered, the samples behind them, and what they earned."""
    start, end = day_window(since, until)
    collected: list[dict[str, Any]] = []
    total_billed = 0
    for row in database.query_all(ANALYTE_SQL, (start, end)):
        billed = int(str(row["billed_cents"] or 0))
        total_billed += billed
        collected.append(
            {
                "analyte": str(row["analyte"]),
                "name": str(row["name"]),
                "method": str(row["method"]),
                "tests": int(str(row["tests"] or 0)),
                "samples": int(str(row["samples"] or 0)),
                "billed_cents": billed,
            }
        )
    rows: list[dict[str, Any]] = []
    for item in collected:
        billed = int(item["billed_cents"])
        rows.append({**item, "share_bp": 10_000 * billed // total_billed if total_billed else 0})
    return sorted(rows, key=lambda item: (-int(item["billed_cents"]), str(item["analyte"])))
