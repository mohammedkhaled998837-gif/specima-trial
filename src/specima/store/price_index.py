"""What an average test costs each client, year by year.

A client's bill moves for two reasons: they order more work, or the work they order costs more. The
revenue reports show the first and hide the second, because a year of growth at a falling price
looks exactly like a year of flat volume. This reads the ordered value of each client's work against
the tests they ordered, per year, and sets it beside the year before.

The price is the ordered price, which is the one the client agreed, rather than what was later
invoiced: a month whose invoice has not been raised still reads, and a cancelled test is left out
because nobody was charged for it.
"""

from typing import Any

from specima.store.base import Database
from specima.store.sample_value import sample_value

BASIS_POINTS = 10_000


def price_index(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and year: the tests ordered, what they came to, and the change in price."""
    years: dict[tuple[str, str], dict[str, int]] = {}
    names: dict[str, str] = {}
    for row in sample_value(database, since=since, until=until, client_code=client_code):
        client = str(row["client"])
        year = str(row["month"])[:4]
        names[client] = str(row["name"])
        bucket = years.setdefault((client, year), {"tests": 0, "value_cents": 0})
        bucket["tests"] += int(row["tests"])
        bucket["value_cents"] += int(row["value_cents"])
    rows: list[dict[str, Any]] = []
    previous: dict[str, tuple[str, int]] = {}
    for (client, year), bucket in sorted(years.items()):
        tests = bucket["tests"]
        per_test = 0 if tests == 0 else bucket["value_cents"] // tests
        entry: dict[str, Any] = {
            "client": client,
            "name": names.get(client, ""),
            "year": year,
            "tests": tests,
            "value_cents": bucket["value_cents"],
            "per_test_cents": per_test,
        }
        before = previous.get(client)
        if before is not None and before[1] > 0:
            entry["previous_year"] = before[0]
            entry["change_bp"] = (per_test - before[1]) * BASIS_POINTS // before[1]
        previous[client] = (year, per_test)
        rows.append(entry)
    rows.sort(key=lambda item: (str(item["client"]), str(item["year"])))
    return rows
