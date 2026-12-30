"""Throughput: how much work the laboratory took in and put out, month by month.

The other reports answer questions about one piece of work; this one answers the
manager's question - are we taking on more than we did last quarter, and are we
releasing it at the same rate. Three counts, all by the month the event happened in:

* samples registered, by the month they were collected;
* tests ordered, by the month they were ordered;
* results released, by the month they were verified.

They are counted from three tables and merged by month here rather than in one
statement, because each count has its own date column and a union would have to
pretend they were the same thing.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import sum_by_month, window

__all__ = ["volume"]


def volume(
    database: Database, *, since: str, until: str, client_id: str | None = None
) -> list[dict[str, Any]]:
    """Samples, tests and releases per month in a window, oldest month first.

    ``client_id`` narrows all three counts to one client's work, which is the version
    a client asks for when they want to know whether their share of the bench is
    growing. Months with no activity are left out: a gap in the table is a month with
    nothing in it, not a month the report failed to read.
    """
    start, end = window(since, until)
    samples = sum_by_month(
        database,
        """
        SELECT substr(s.collected_at, 1, 7) AS month, count(*) AS amount
        FROM samples s
        WHERE s.collected_at >= ? AND s.collected_at < ?
          AND (? IS NULL OR s.client_id = ?)
        GROUP BY month
        """,
        (start, end, client_id, client_id),
    )
    tests = sum_by_month(
        database,
        """
        SELECT substr(st.ordered_at, 1, 7) AS month, count(*) AS amount
        FROM sample_tests st
        JOIN samples s ON s.id = st.sample_id
        WHERE st.ordered_at >= ? AND st.ordered_at < ?
          AND (? IS NULL OR s.client_id = ?)
        GROUP BY month
        """,
        (start, end, client_id, client_id),
    )
    released = sum_by_month(
        database,
        """
        SELECT substr(r.verified_at, 1, 7) AS month, count(*) AS amount
        FROM results r
        JOIN sample_tests st ON st.id = r.sample_test_id
        JOIN samples s ON s.id = st.sample_id
        WHERE r.status IN ('released', 'amended')
          AND r.verified_at IS NOT NULL
          AND r.verified_at >= ? AND r.verified_at < ?
          AND (? IS NULL OR s.client_id = ?)
        GROUP BY month
        """,
        (start, end, client_id, client_id),
    )
    months = sorted(set(samples) | set(tests) | set(released))
    return [
        {
            "month": month,
            "samples": samples.get(month, 0),
            "tests": tests.get(month, 0),
            "released": released.get(month, 0),
        }
        for month in months
    ]
