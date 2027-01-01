"""Finished work nobody has billed, grouped by the method that did it.

The per-client unbilled figure answers "how much of whose money is sitting there", which is what
an account manager asks. The bench asks a different question: which method is producing work that
never reaches an invoice, because that is where a billing rule is missing - a test type the invoice
builder skips, a price the builder cannot resolve, a release the clerk cannot see.

Each row is one method with the number of released tests on no invoice line, what they are worth,
and how many days the oldest has waited since its release.
"""

from typing import Any

from specima.store.base import Database
from specima.store.unbilled import unbilled_by


def unbilled_by_method(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per method: released tests on no invoice, what they are worth, and the oldest wait."""
    return unbilled_by(database, "method", at=at, client_code=client_code)
