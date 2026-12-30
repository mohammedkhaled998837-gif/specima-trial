"""Document numbers: the sequence a client reads, one per year.

Invoices, credit notes and quotes each carry a number a person says out loud, so
the sequence has to be dense and per-year: ``INV-2026-00001``. The table comes
from a closed allowlist because it reaches SQL text, and the count is taken
inside the caller's transaction so two documents in one commit cannot collide.
"""

from __future__ import annotations

from datetime import date
from typing import Final

from specima.store.base import Database
from specima.store.sqlident import NUMBERED_TABLES, table_name

# Which prefix each numbered document uses. The set is closed: a table that is
# not here has no numbers, and asking for one is a programming error, not a
# runtime surprise.
PREFIXES: Final[dict[str, str]] = {
    "invoices": "INV",
    "credit_notes": "CRN",
    "quotes": "QT",
}


def next_number(database: Database, *, table: str, issued: date) -> str:
    """The next number in ``table``'s yearly sequence, as of ``issued``."""
    safe = table_name(table, allowed=NUMBERED_TABLES)
    prefix = PREFIXES[safe]
    count = database.scalar(f"SELECT count(*) FROM {safe}")  # nosec B608
    existing = int(str(count or 0))
    return f"{prefix}-{issued.year}-{existing + 1:05d}"
