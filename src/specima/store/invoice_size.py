"""The shape of the invoice book: how many invoices, at what size, and what each band is worth.

A month's revenue can come from four large accounts or forty small ones, and the two months look
identical in every total the office already reports. This splits each month's issued invoices into
four size bands and gives each band its count, its value and its share of the month, so a change in
the mix - one big client leaving, a crowd of small ones arriving - is visible before it reaches the
year's numbers.

Only invoices the office actually raised count: drafts have not been sent and voided ones were
withdrawn, and both would distort the mix.
"""

from collections import defaultdict
from typing import Any

from specima.clock import parse_date
from specima.store.base import Database

SIZE_SQL = """
    WITH book AS (
        SELECT substr(issue_date, 1, 7) AS month, total_cents
        FROM invoices
        WHERE status IN ('issued', 'part_paid', 'paid')
          AND substr(issue_date, 1, 10) BETWEEN ? AND ?
    ), sized AS (
        SELECT month,
               total_cents,
               CASE WHEN total_cents < 100000 THEN 'under 1k'
                    WHEN total_cents < 500000 THEN '1k-5k'
                    WHEN total_cents < 2000000 THEN '5k-20k'
                    ELSE '20k+' END AS bucket,
               CASE WHEN total_cents < 100000 THEN 1
                    WHEN total_cents < 500000 THEN 2
                    WHEN total_cents < 2000000 THEN 3
                    ELSE 4 END AS bucket_rank
        FROM book
    )
    SELECT month,
           bucket,
           count(*) AS invoices,
           sum(total_cents) AS total_cents
    FROM sized
    GROUP BY month, bucket, bucket_rank
    ORDER BY month, bucket_rank
"""


def invoice_size(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Invoices issued in the window, banded by size, month by month."""
    start = parse_date(since[:10]).isoformat()
    end = parse_date(until[:10]).isoformat()
    rows: list[dict[str, Any]] = []
    month_totals: dict[str, int] = defaultdict(int)
    for row in database.query_all(SIZE_SQL, (start, end)):
        total = int(str(row["total_cents"] or 0))
        month = str(row["month"])
        month_totals[month] += total
        rows.append(
            {
                "month": month,
                "bucket": str(row["bucket"]),
                "invoices": int(str(row["invoices"])),
                "total_cents": total,
                "share_bp": 0,
            }
        )
    return _with_shares(rows, month_totals)


def _with_shares(rows: list[dict[str, Any]], month_totals: dict[str, int]) -> list[dict[str, Any]]:
    """Give each band its share of the month, and put the rounding remainder on the largest band.

    Integer division leaves a few basis points unassigned; without them the bands of a month would
    add up to 99.98% and a reader would be right to distrust the table. The largest band absorbs the
    remainder, so the shares always total exactly 10000.
    """
    by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        month_total = month_totals[row["month"]]
        row["share_bp"] = 0 if month_total == 0 else row["total_cents"] * 10_000 // month_total
        by_month[row["month"]].append(row)
    for month_rows in by_month.values():
        residual = 10_000 - sum(row["share_bp"] for row in month_rows)
        if residual:
            largest = max(month_rows, key=lambda row: row["total_cents"])
            largest["share_bp"] += residual
    return rows
