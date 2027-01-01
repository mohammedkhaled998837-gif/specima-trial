"""What kind of work the laboratory took in, and what each kind was worth.

The volume and revenue reports answer how much came through and what it earned. This answers what it
was: a month of drinking water is a month of cheap tests run in bulk, and a month of soil is fewer
samples carrying more tests each and a longer bench time. Read per matrix it says whether the bench
is being asked to do more of the same or something different, which is the question a rota and a
purchase order both start from, and the share column says which kind pays for the month.

Each row is a matrix over the samples received in the window: how many arrived, how many tests they
carried, the tests per sample, what the tests were billed at, and the share of the window's
billing in basis points. Billing counts the test lines of invoices that were not voided, so a credit
or a rush premium is not part of it. The matrix that earned most comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

MIX_SQL = """
    WITH intake AS (
        SELECT s.id AS sample_id, s.matrix AS matrix
        FROM samples s
        WHERE s.received_at IS NOT NULL
          AND substr(s.received_at, 1, 10) BETWEEN ? AND ?
    ),
    counted AS (
        SELECT i.matrix AS matrix,
               count(DISTINCT i.sample_id) AS samples,
               count(t.id) AS tests
        FROM intake i
        LEFT JOIN sample_tests t ON t.sample_id = i.sample_id
        GROUP BY i.matrix
    ),
    billed AS (
        SELECT s.matrix,sum(l.amount_cents) AS billed_cents
        FROM line_postings l JOIN sample_tests t ON t.id=l.sample_test_id
        JOIN samples s ON s.id=t.sample_id
        WHERE l.kind='test' AND l.issue_date BETWEEN ? AND ?
        GROUP BY s.matrix
    ),
    categories AS (SELECT matrix FROM counted UNION SELECT matrix FROM billed)
    SELECT k.matrix,coalesce(c.samples,0) AS samples,coalesce(c.tests,0) AS tests,
           coalesce(b.billed_cents,0) AS billed_cents
    FROM categories k LEFT JOIN counted c ON c.matrix=k.matrix
    LEFT JOIN billed b ON b.matrix=k.matrix
    ORDER BY k.matrix
"""


def matrix_mix(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per matrix: the samples received, the tests they carried, and what those were billed at."""
    start, end = day_window(since, until)
    collected: list[dict[str, Any]] = []
    total_billed = 0
    for row in database.query_all(MIX_SQL, (start, end, start, end)):
        samples = int(str(row["samples"] or 0))
        tests = int(str(row["tests"] or 0))
        billed = int(str(row["billed_cents"] or 0))
        total_billed += billed
        collected.append(
            {
                "matrix": str(row["matrix"]),
                "samples": samples,
                "tests": tests,
                "tests_per_sample": round(tests / samples, 1) if samples else 0.0,
                "billed_cents": billed,
            }
        )
    rows: list[dict[str, Any]] = []
    for item in collected:
        billed = int(item["billed_cents"])
        rows.append(
            {
                **item,
                "share_bp": 10_000 * billed // total_billed if total_billed else 0,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["billed_cents"]), str(item["matrix"])))
