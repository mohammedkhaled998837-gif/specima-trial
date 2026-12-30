"""Counters: how much work this laboratory has actually done.

A counter answers a question a laboratory manager asks out loud ("how many
samples did we take on this month?") and a monitoring system asks silently. Both
are answered from the same rows, and those rows are written inside the
transaction that does the work: a registration that rolls back leaves no counter,
so the number is never a second opinion about the data, it is the data.

The set of counters is closed. :data:`COUNTER_HELP` names every one that exists,
which is what lets the exposition carry a `# HELP` line and what stops a typo
from creating a metric nobody can explain.
"""

from typing import Final

from specima.store.base import Database, Repository

COUNTER_HELP: Final[dict[str, str]] = {
    "samples_registered": "Samples registered for a client.",
    "instruments_registered": "Instruments registered for the bench.",
    "results_released": "Results released to the client after verification.",
    "invoices_issued": "Invoices issued.",
}


def bump(database: Database, name: str, amount: int = 1) -> int:
    """Add to a counter inside the caller's transaction and return the new value.

    Callers are the repository methods that do the work, so the increment lands
    in the same commit as the row it counts. ``amount`` is for the batch paths: a
    file of forty results bumps forty times in one transaction.
    """
    if name not in COUNTER_HELP:
        raise KeyError(f"unknown counter: {name}")
    if amount <= 0:
        raise ValueError("a counter only moves forward")
    database.execute(
        """
        INSERT INTO counters (name, value, updated_at) VALUES (?, ?, ?)
        ON CONFLICT (name) DO UPDATE SET value = value + excluded.value,
                                        updated_at = excluded.updated_at
        """,
        (name, amount, database.now_text()),
    )
    row = database.query_one("SELECT value FROM counters WHERE name = ?", (name,))
    return int(row["value"]) if row is not None else amount


def snapshot(database: Database) -> dict[str, int]:
    """Every counter that has moved, by name.

    A counter that has never moved is absent rather than zero: the exposition
    then shows only work this installation has done, and a scrape after the first
    sample does not look like a scrape of a different system.
    """
    rows = database.query_all("SELECT name, value FROM counters ORDER BY name")
    return {str(row["name"]): int(row["value"]) for row in rows}


class CounterRepository(Repository):
    """The counters as a repository, for callers that already hold one."""

    def bump(self, name: str, amount: int = 1) -> int:
        return bump(self.database, name, amount)

    def snapshot(self) -> dict[str, int]:
        return snapshot(self.database)
