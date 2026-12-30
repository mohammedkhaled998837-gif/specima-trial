"""What the hold queue has been worth, month by month.

The hold-value report prices the requests made in a window; one window says whether the queue is a
paperwork problem today, and it cannot say whether it has been growing all quarter. Read month by
month the same figure becomes a trend, and a queue that doubled while the bench stayed the same size
is a staffing decision rather than a busy week.

Each row is a month's own requests: the tests held, how many were still undecided, what they were
ordered at, and the change on the month before. The rule is the hold-value report's own - a released
test is waiting on nothing and a cancelled one was never going to be billed - so the tables agree.
"""

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.hold_value import hold_value
from specima.store.reports import month_ends_back

BASIS_POINTS = 10_000


def hold_trend(
    database: Database, *, at: str, months: int = 6, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per month: the tests held, the undecided ones, their value and the month's change."""
    if isinstance(months, bool) or not isinstance(months, int):
        raise InputError("the number of months must be whole", months=months)
    if months <= 0:
        raise InputError("the number of months must be positive", months=months)
    day = parse_date(at[:10])
    rows: list[dict[str, Any]] = []
    previous: int | None = None
    for end in month_ends_back(day, months):
        start = end.replace(day=1)
        held = hold_value(
            database, since=start.isoformat(), until=end.isoformat(), client_code=client_code
        )
        tests = sum(int(row["tests"]) for row in held)
        undecided = sum(int(row["undecided"]) for row in held)
        value = sum(int(row["value_cents"]) for row in held)
        entry: dict[str, Any] = {
            "month": end.isoformat()[:7],
            "clients": len(held),
            "tests": tests,
            "undecided": undecided,
            "value_cents": value,
        }
        if previous is not None:
            entry["change_cents"] = value - previous
            if previous > 0:
                entry["change_bp"] = (value - previous) * BASIS_POINTS // previous
        previous = value
        rows.append(entry)
    return rows
