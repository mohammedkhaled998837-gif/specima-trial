"""What the open invoices are expected to bring in, week by week.

A cash forecast is not a promise: it says what would arrive if every client paid on the
day the invoice says. That is still the number the office plans around, so this report
puts it in the buckets a plan is written in - the money already late, then seven-day
steps from the report day - and names what falls past the horizon rather than dropping
it, because the invoices beyond the horizon are still owed.

The amount is what each invoice still owes on the report day, which is the rule
`report aging` buckets and `report receivables` groups: a draft was never sent, a void
invoice asked for nothing, and cash that arrived and was not applied is the client's
credit, not settlement.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.money_reports import open_invoices


def expected_collections(
    database: Database, *, at: str, within_days: int = 90
) -> list[dict[str, Any]]:
    """Open invoices bucketed by the week their due date falls in, from a day.

    The first bucket is ``overdue`` - due before the report day, and so expected now
    rather than in a week. The rest are seven-day windows starting on the report day, and
    anything due past the horizon lands in ``beyond`` with its total, so the buckets
    always add up to what the invoices owe. An empty bucket is left out: a plan with
    nothing in a week does not need a row for it.
    """
    moment = parse_date(at[:10])
    if within_days <= 0:
        raise InputError("the horizon must be at least one day", within_days=within_days)
    buckets: list[dict[str, Any]] = [{"bucket": "overdue", "invoices": 0, "expected_cents": 0}]
    start = moment
    while start <= moment + timedelta(days=within_days - 1):
        end = start + timedelta(days=6)
        buckets.append(
            {
                "bucket": f"{start.isoformat()}..{end.isoformat()}",
                "invoices": 0,
                "expected_cents": 0,
            }
        )
        start = end + timedelta(days=1)
    buckets.append({"bucket": "beyond", "invoices": 0, "expected_cents": 0})
    horizon = moment + timedelta(days=within_days - 1)
    for row in open_invoices(database, at=at):
        due = parse_date(str(row["due_date"]))
        index = _bucket_index(due=due, moment=moment, horizon=horizon, buckets=len(buckets))
        buckets[index]["invoices"] = int(buckets[index]["invoices"]) + 1
        buckets[index]["expected_cents"] = int(buckets[index]["expected_cents"]) + int(
            row["outstanding_cents"]
        )
    return [bucket for bucket in buckets if int(bucket["invoices"]) > 0]


def _bucket_index(*, due: date, moment: date, horizon: date, buckets: int) -> int:
    """Which bucket an invoice's due date falls in; the last one holds the rest."""
    if due < moment:
        return 0
    if due > horizon:
        return buckets - 1
    return 1 + (due - moment).days // 7
