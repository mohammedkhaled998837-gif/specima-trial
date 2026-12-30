"""Whether each instrument pays for itself.

The cost report says what an instrument cost to keep working and the revenue report says what it
brought in; read side by side they answer the question the capital plan is actually about, and read
apart they do not. This puts the two on one row per instrument: the money in, the money out, the
difference, and the money earned as a percentage of the machine's own upkeep.

An instrument with cost and no revenue carries a percentage of zero rather than an absent one,
because there is a number to divide - the money was spent and nothing came back. A machine with no
cost in the window has no percentage at all, since there is nothing to measure against.
"""

from typing import Any

from specima.store.base import Database
from specima.store.instrument_cost import instrument_cost
from specima.store.instrument_revenue import instrument_revenue


def instrument_payback(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per instrument in the window: what it earned, what it cost and the difference."""
    earned: dict[str, int] = {}
    for revenue_row in instrument_revenue(database, since=since, until=until):
        instrument = str(revenue_row["instrument"])
        earned[instrument] = earned.get(instrument, 0) + int(revenue_row["billed_cents"])
    rows: list[dict[str, Any]] = []
    for cost_row in instrument_cost(database, since=since, until=until):
        instrument = str(cost_row["instrument"])
        revenue = earned.get(instrument, 0)
        cost = int(cost_row["cost_cents"])
        row: dict[str, Any] = {
            "instrument": instrument,
            "name": cost_row["name"],
            "tests": int(cost_row["tests"]),
            "cost_cents": cost,
            "earned_cents": revenue,
            "net_cents": revenue - cost,
        }
        if cost > 0:
            row["cover_percent"] = revenue * 100 // cost
        rows.append(row)
    rows.sort(key=lambda item: (int(item["net_cents"]), str(item["instrument"])))
    return rows
