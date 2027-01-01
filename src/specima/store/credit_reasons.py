"""Where the money given back went: credit notes by the reason they were issued for.

A credit note list answers what was credited; it does not answer why, and the why is what a
manager can act on - a month of goodwill credits is a service problem, a month of price
corrections is a quoting problem. This module groups the credit notes of a window by the reason
recorded on them, month by month, with what each reason cost and its share of the window.

A reason is whatever was typed when the note was issued, so the same sentence typed two ways is
two rows: the report shows the reasons as they were recorded rather than guessing at categories.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

REASONS_SQL = """
    SELECT substr(n.issued_on, 1, 7) AS month, n.reason AS reason,
           count(*) AS notes, coalesce(sum(n.amount_cents), 0) AS amount_cents
    FROM credit_postings n
    WHERE n.issued_on >= ? AND n.issued_on <= ?
    GROUP BY month, reason
    ORDER BY month, amount_cents DESC, reason
"""


def credits_by_reason(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per month and reason: the notes issued and what they came to, largest first."""
    start, end = day_window(since, until)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(REASONS_SQL, (start, end)):
        rows.append(
            {
                "month": str(row["month"]),
                "reason": str(row["reason"]),
                "notes": int(str(row["notes"])),
                "amount_cents": int(str(row["amount_cents"])),
            }
        )
    total = sum(int(row["amount_cents"]) for row in rows)
    for entry in rows:
        entry["share_bp"] = 0 if total == 0 else int(entry["amount_cents"]) * 10_000 // total
    return rows
