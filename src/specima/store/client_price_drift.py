"""Whether each client is paying more or less for a test than they did last period.

`report client-price` reads the mean price month by month, which shows the shape of a year but not
the answer to the question asked when a client rings about their bill: is this visit dearer than the
last one. This is the same client read twice - the mean price of a test in the window against the
window of equal length immediately before it - so a price list change, a discount that lapsed or a
rush surcharge that has become routine shows up as one number in cents.

Each row is a client with the tests billed in the window, the mean price per test, the same mean for
the period before, and the change in cents. The price is read off the invoice lines of invoices that
were not voided, so a credit note is not a price cut. A client with no billed test before the window
shows its whole mean as the change. The client whose price rose most comes first.
"""

from datetime import timedelta
from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of
from specima.store.reports import day_window

DRIFT_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           sum(CASE WHEN substr(i.issue_date, 1, 10) BETWEEN ? AND ? THEN 1 ELSE 0 END)
             AS now_tests,
           sum(CASE WHEN substr(i.issue_date, 1, 10) BETWEEN ? AND ?
                    THEN l.amount_cents ELSE 0 END) AS now_cents,
           sum(CASE WHEN substr(i.issue_date, 1, 10) BETWEEN ? AND ? THEN 1 ELSE 0 END)
             AS prior_tests,
           sum(CASE WHEN substr(i.issue_date, 1, 10) BETWEEN ? AND ?
                    THEN l.amount_cents ELSE 0 END) AS prior_cents
    FROM invoice_lines l
    JOIN invoices i ON i.id = l.invoice_id
    JOIN clients c ON c.id = i.client_id
    WHERE l.kind = 'test'
      AND i.status <> 'void'
      AND substr(i.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR i.client_id = ?)
    GROUP BY c.id
    ORDER BY c.code
"""


def client_price_drift(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the mean price per test now and before, and the change in cents."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    length = (parse_date(end[:10]) - parse_date(start[:10])).days + 1
    prior_end = (parse_date(start[:10]) - timedelta(days=1)).isoformat()
    prior_start = (parse_date(start[:10]) - timedelta(days=length)).isoformat()
    rows: list[dict[str, Any]] = []
    for row in as_of(
        database,
        end,
        DRIFT_SQL,
        (
            start,
            end,
            start,
            end,
            prior_start,
            prior_end,
            prior_start,
            prior_end,
            prior_start,
            end,
            client_id,
            client_id,
        ),
    ):
        now_tests = int(str(row["now_tests"] or 0))
        prior_tests = int(str(row["prior_tests"] or 0))
        if now_tests == 0:
            continue
        now_mean = int(str(row["now_cents"] or 0)) // now_tests
        prior_mean = int(str(row["prior_cents"] or 0)) // prior_tests if prior_tests else now_mean
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "tests": now_tests,
                "mean_cents": now_mean,
                "prior_mean_cents": prior_mean,
                "change_cents": now_mean - prior_mean,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["change_cents"]), str(item["client"])))
