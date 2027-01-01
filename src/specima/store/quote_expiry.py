"""Quotes that are about to lapse, and quotes that already have.

A quote has a validity date, and a quote nobody answered before it passed is work the office
priced and then lost by not asking again. `quote expire` records the decision one document at a
time; this module is the list that says which documents need it - the ones whose validity closes
inside a horizon, and the ones whose validity closed while they were still marked as sent.

Both lists are read as of a day and only ever hold quotes still marked `sent`: an accepted or
declined quote was answered, and a draft was never sent to anybody.
"""

from datetime import date, timedelta
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.money_days import as_of

QUOTE_SQL = """
    SELECT q.number AS number, q.issue_date AS issued_on, q.valid_until AS valid_until,
           q.total_cents AS total_cents, c.code AS client, c.name AS name
    FROM quotes q
    JOIN clients c ON c.id = q.client_id
    WHERE q.status = 'sent'
      AND q.valid_until >= ? AND q.valid_until <= ?
    ORDER BY q.valid_until, q.number
"""


def _rows(database: Database, start: str, end: str, moment: date) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in as_of(database, moment.isoformat(), QUOTE_SQL, (start, end)):
        valid_until = parse_date(str(row["valid_until"])[:10])
        rows.append(
            {
                "quote": str(row["number"]),
                "client": str(row["client"]),
                "name": str(row["name"]),
                "issued_on": str(row["issued_on"]),
                "valid_until": valid_until.isoformat(),
                "days_left": (valid_until - moment).days,
                "total_cents": int(str(row["total_cents"])),
            }
        )
    return rows


def expiring_quotes(database: Database, *, at: str, days: int = 7) -> list[dict[str, Any]]:
    """Quotes still waiting for an answer whose validity closes inside the horizon.

    The day asked about is included, so a quote that lapses today is on the list with nothing
    left rather than falling between the two readings.
    """
    if days < 0:
        raise InputError("the horizon cannot be negative", days=days)
    moment = parse_date(at[:10])
    return _rows(database, moment.isoformat(), (moment + timedelta(days=days)).isoformat(), moment)


def lapsed_quotes(database: Database, *, at: str) -> list[dict[str, Any]]:
    """Quotes whose validity has passed while they were still marked as sent, oldest first."""
    moment = parse_date(at[:10])
    yesterday = (moment - timedelta(days=1)).isoformat()
    return _rows(database, "0001-01-01", yesterday, moment)
