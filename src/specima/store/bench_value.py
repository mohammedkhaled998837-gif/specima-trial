"""What an hour of each method's bench time earns.

Turnaround says how long a method takes and the revenue report says what it billed, and neither
answer decides anything on its own: a slow method that bills well is a machine worth buying and a
fast one that bills badly is a line to reprice. Divided, they are the number the laboratory argues
with - the money one bench hour of this method brings in.

Minutes come from released results, weighted by how many results each method-analyte carried, and
the money comes from the invoice lines that named a test. A method with released work and no billing
in the window has no hourly figure rather than a zero one: nothing was billed, which is a different
complaint from being cheap.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import turnaround_by_method
from specima.store.revenue_mix import revenue_by_method


def bench_value(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method in the window: the tests, the minutes they took and the money per bench hour."""
    released: dict[str, list[dict[str, Any]]] = {}
    for entry in turnaround_by_method(database, since=since, until=until):
        released.setdefault(str(entry["method"]), []).append(entry)
    rows: list[dict[str, Any]] = []
    for billed in revenue_by_method(database, since=since, until=until):
        method = str(billed["method"])
        entries = released.get(method, [])
        results = sum(int(entry["released"]) for entry in entries)
        minutes = sum(int(entry["released"]) * int(entry["mean_minutes"]) for entry in entries)
        row: dict[str, Any] = {
            "method": method,
            "name": billed["name"],
            "tests": int(billed["tests"]),
            "released": results,
            "mean_minutes": 0 if results == 0 else minutes // results,
            "billed_cents": int(billed["amount_cents"]),
        }
        if minutes > 0:
            row["per_hour_cents"] = int(billed["amount_cents"]) * 60 // minutes
        rows.append(row)
    rows.sort(key=lambda item: (-int(item.get("per_hour_cents", 0)), str(item["method"])))
    return rows
