"""Whether the unbilled pile is growing.

Released work that no invoice has claimed is money the laboratory has spent and not asked for. One
month's figure is a fact; six of them are a decision about the billing run, because a pile that
doubles while the work stays flat is a clerk who stopped, and a pile that grows with the work is a
month that was busier than usual.

This reads the pile at the end of each month in the window and sets each month beside the one before
it. The value is the price the tests were ordered at, and a test counts once it is released and no
invoice line names it - the same rule the unbilled report uses, so the two tables agree.
"""

from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.reports import month_ends_back
from specima.store.unbilled import unbilled_work

BASIS_POINTS = 10_000


def unbilled_trend(
    database: Database, *, at: str, months: int = 6, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per month-end: the unbilled tests, their value, and the change on the month before."""
    if isinstance(months, bool) or not isinstance(months, int):
        raise InputError("the number of months must be whole", months=months)
    if months <= 0:
        raise InputError("the number of months must be positive", months=months)
    day = parse_date(at[:10])
    rows: list[dict[str, Any]] = []
    previous: int | None = None
    for month_end in month_ends_back(day, months):
        end = min(month_end, day)
        work = unbilled_work(database, at=end.isoformat(), client_code=client_code)
        tests = sum(int(row["tests"]) for row in work)
        value = sum(int(row["value_cents"]) for row in work)
        entry: dict[str, Any] = {
            "month": end.isoformat()[:7],
            "clients": len(work),
            "tests": tests,
            "value_cents": value,
        }
        if previous is not None:
            entry["change_cents"] = value - previous
            if previous > 0:
                entry["change_bp"] = (value - previous) * BASIS_POINTS // previous
        previous = value
        rows.append(entry)
    return rows
