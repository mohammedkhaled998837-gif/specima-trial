"""What the hold queue is worth: money waiting on a decision about time.

A hold-time extension is the laboratory asking for more time than the method allows. Some are
granted and the work goes ahead, some are still waiting on a supervisor, and some are refused and
the test has to be repeated. The hold reports count the requests and give the reasons; none of them
says what is sitting behind them, and that is what tells a supervisor whether the queue is
paperwork or a week of billing stuck in an inbox.

The value of a held test is the price it was ordered at, counted once however many extensions it
took. A released test is waiting on nothing and a cancelled one was never going to be billed, so
neither counts. Requests count by the day they were made.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import scope_and_rows

HOLD_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           count(*) AS tests,
           sum(CASE WHEN EXISTS (
                   SELECT 1 FROM hold_extensions h2
                   WHERE h2.sample_test_id = t.id AND h2.status = 'requested'
               ) THEN 1 ELSE 0 END) AS undecided,
           coalesce(sum(t.price_cents), 0) AS value_cents
    FROM (
        SELECT DISTINCT sample_test_id FROM hold_extensions
        WHERE substr(requested_at, 1, 10) BETWEEN ? AND ?
    ) h
    JOIN sample_tests t ON t.id = h.sample_test_id
    JOIN samples s ON s.id = t.sample_id
    JOIN clients c ON c.id = s.client_id
    WHERE t.status NOT IN ('released', 'cancelled')
      AND (? IS NULL OR c.id = ?)
    GROUP BY c.id
    ORDER BY value_cents DESC, c.code
"""


def hold_value(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the tests held, how many are undecided, and the money waiting behind them."""
    (start, end, client_id), rows = scope_and_rows(
        database, since=since, until=until, client_code=client_code
    )
    for row in database.query_all(HOLD_SQL, (start, end, client_id, client_id)):
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "tests": int(str(row["tests"] or 0)),
                "undecided": int(str(row["undecided"] or 0)),
                "value_cents": int(str(row["value_cents"] or 0)),
            }
        )
    return rows
