"""Whether each account is paying faster than it did a year ago.

Days sales outstanding on its own is a number without a direction: eleven days is good news for a
client who used to take thirty and bad news for one who used to take seven. The credit controller
needs the direction, and the honest comparison is the same window a year earlier rather than the
quarter before, because the work and the money are both seasonal.

Each row is one client with the invoices that settled in the window, the mean days they took, the
same figures a year earlier, and the change in days. Negative is the client paying faster, which is
the row a collection call should not start with.
"""

from typing import Any

from specima.store.base import Database
from specima.store.dso import days_to_pay
from specima.store.reports import prior_year_window


def dso_pace(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the days to pay now, the same window a year earlier, and the change."""
    earlier_since, earlier_until = prior_year_window(since, until)
    current = {
        str(row["client"]): row
        for row in days_to_pay(database, since=since, until=until, client_code=client_code)
    }
    before = {
        str(row["client"]): row
        for row in days_to_pay(
            database, since=earlier_since, until=earlier_until, client_code=client_code
        )
    }
    rows: list[dict[str, Any]] = []
    for client, row in current.items():
        mean_days = int(row["mean_days"])
        entry: dict[str, Any] = {
            "client": client,
            "name": row["name"],
            "settled": int(row["settled"]),
            "mean_days": mean_days,
            "prior_settled": 0,
            "prior_mean_days": 0,
        }
        prior = before.get(client)
        if prior is not None:
            entry["prior_settled"] = int(prior["settled"])
            entry["prior_mean_days"] = int(prior["mean_days"])
            entry["change_days"] = mean_days - int(prior["mean_days"])
        rows.append(entry)
    rows.sort(key=lambda item: (-int(item.get("change_days", 0)), str(item["client"])))
    return rows
