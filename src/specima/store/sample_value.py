"""What an average sample is worth to each account, month by month.

Two accounts sending the same number of samples can be worth ten times apart, because one orders a
single field test and the other a full suite. The volume reports count the samples and the revenue
reports count the money, and neither divides one by the other, so the account that is expensive to
handle and cheap to bill never shows up as such.

This reads the ordered value of each month's samples against the number of samples, per client. The
value is what the tests were ordered at - the price the client agreed - rather than what was later
invoiced, so a month whose invoice has not been raised yet still reads. Cancelled tests carry no
value, because the client was not charged for them.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import window_rows

VALUE_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           substr(s.collected_at, 1, 7) AS month,
           count(DISTINCT s.id) AS samples,
           count(CASE WHEN st.status <> 'cancelled' THEN 1 END) AS tests,
           coalesce(sum(CASE WHEN st.status <> 'cancelled' THEN st.price_cents ELSE 0 END), 0)
               AS value_cents
    FROM samples s
    JOIN clients c ON c.id = s.client_id
    LEFT JOIN sample_tests st ON st.sample_id = s.id
    WHERE substr(s.collected_at, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id, month
    ORDER BY month, value_cents DESC, c.code
"""


def sample_value(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and month: samples, ordered tests, ordered value, and value per sample."""

    rows: list[dict[str, Any]] = []
    for row in window_rows(
        database, since=since, until=until, client_code=client_code, sql=VALUE_SQL
    ):
        samples = int(str(row["samples"] or 0))
        value = int(str(row["value_cents"] or 0))
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "month": str(row["month"]),
                "samples": samples,
                "tests": int(str(row["tests"] or 0)),
                "value_cents": value,
                "value_per_sample_cents": 0 if samples == 0 else value // samples,
            }
        )
    return rows
