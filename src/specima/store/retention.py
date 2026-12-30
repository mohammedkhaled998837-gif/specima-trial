"""Sample retention: what has been on the shelf longer than it should be.

A laboratory keeps a sample for a fixed period after it arrives - long enough to re-run a
result a client queries, short enough that the store is not a museum. The disposal itself is
one command per sample, so nothing forced the list to be looked at; this module produces it:
every sample received more than the retention period before the day asked about and not yet
disposed, with the day it became due.
"""

from datetime import timedelta
from typing import Any

from specima.clock import parse_date
from specima.errors import InputError
from specima.store.base import Database
from specima.store.lookup import client_id_by_code

DEFAULT_RETENTION_DAYS = 30

HELD_SQL = """
    SELECT s.code AS sample, s.matrix AS matrix, s.status AS status,
           s.received_at AS received_on, c.code AS client
    FROM samples s
    JOIN clients c ON c.id = s.client_id
    WHERE s.received_at IS NOT NULL
      AND s.status NOT IN ('disposed', 'rejected')
      AND (? IS NULL OR s.client_id = ?)
    ORDER BY s.received_at, s.code
"""


def retention_due(
    database: Database,
    *,
    at: str,
    days: int = DEFAULT_RETENTION_DAYS,
    client_code: str | None = None,
) -> list[dict[str, Any]]:
    """Every sample still held past the retention period, the oldest arrival first.

    The clock starts when the sample arrived, not when it was collected: what the laboratory
    is holding is what it received, and a sample that sat in a courier's van for three days
    has not been on the shelf for three of them.
    """
    if days < 0:
        raise InputError("the retention period cannot be negative", days=days)
    moment = parse_date(at[:10])
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(HELD_SQL, (client_id, client_id)):
        received = parse_date(str(row["received_on"])[:10])
        held = (moment - received).days
        if held < days:
            continue
        rows.append(
            {
                "sample": str(row["sample"]),
                "client": str(row["client"]),
                "matrix": str(row["matrix"]),
                "status": str(row["status"]),
                "received_on": received.isoformat(),
                "days_held": held,
                "due_on": (received + timedelta(days=days)).isoformat(),
            }
        )
    return rows


def retention_by_matrix(
    database: Database,
    *,
    at: str,
    days: int = DEFAULT_RETENTION_DAYS,
    client_code: str | None = None,
) -> list[dict[str, Any]]:
    """The disposal list added up per matrix, the largest pile first.

    The store is emptied a shelf at a time, so the question the technician asks is which
    matrix is piling up and which one has been sitting there longest - a count and one sample
    code that is the worst of them.
    """
    grouped: dict[str, dict[str, Any]] = {}
    for row in retention_due(database, at=at, days=days, client_code=client_code):
        entry = grouped.setdefault(
            str(row["matrix"]),
            {"matrix": str(row["matrix"]), "samples": 0, "oldest_days": 0, "oldest": ""},
        )
        entry["samples"] = int(entry["samples"]) + 1
        if int(row["days_held"]) > int(entry["oldest_days"]):
            entry["oldest_days"] = int(row["days_held"])
            entry["oldest"] = str(row["sample"])
    return sorted(grouped.values(), key=lambda item: (-int(item["samples"]), str(item["matrix"])))


STORE_SQL = """
    SELECT s.matrix AS matrix, s.received_at AS received_on
    FROM samples s
    WHERE s.received_at IS NOT NULL
      AND s.status NOT IN ('disposed', 'rejected')
"""


def store_load(
    database: Database,
    *,
    at: str,
    days: int = DEFAULT_RETENTION_DAYS,
    horizon_days: int = 7,
) -> list[dict[str, Any]]:
    """What the store is holding, per matrix, and what falls due inside the horizon.

    The disposal list says what to take off the shelf today; this says what the shelf looks
    like - how much of each matrix is in it, how old the oldest is, and how many more become
    due in the next week, which is the figure that decides whether the technician comes in on
    Thursday or next Tuesday.
    """
    if days < 0:
        raise InputError("the retention period cannot be negative", days=days)
    if horizon_days < 0:
        raise InputError("the horizon cannot be negative", horizon_days=horizon_days)
    moment = parse_date(at[:10])
    piles: dict[str, dict[str, Any]] = {}
    for row in database.query_all(STORE_SQL, ()):
        received = parse_date(str(row["received_on"])[:10])
        held = (moment - received).days
        if held < 0:
            continue
        entry = piles.setdefault(
            str(row["matrix"]),
            {"matrix": str(row["matrix"]), "held": 0, "due": 0, "due_soon": 0, "oldest_days": 0},
        )
        entry["held"] = int(entry["held"]) + 1
        entry["oldest_days"] = max(int(entry["oldest_days"]), held)
        if held >= days:
            entry["due"] = int(entry["due"]) + 1
        elif held >= days - horizon_days:
            entry["due_soon"] = int(entry["due_soon"]) + 1
    return sorted(piles.values(), key=lambda item: (-int(item["held"]), str(item["matrix"])))
