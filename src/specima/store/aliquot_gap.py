"""The parts a sample was split into that no test ever took to the instrument.

`report aliquot-usage` says how many aliquots came out of each month's intake, which is a volume
question. This is the other half of it: of the parts prepared in the window, how many a test
actually names. A tube that was labelled, filled and never used cost a consumable and an analyst's
minute, and the account that leaves the most of them behind is the one whose handling is
underpriced.

Each row is a client with the aliquots created for its samples in the window, how many of them a
test names, the unused count, and the unused share in basis points. A test can name an aliquot
created in an earlier window, so the used count is read from the tests ordered in the window and may
exceed the parts created in it; the unused count is never allowed below zero for that reason. The
client with the most unused parts comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window

GAP_SQL = """
    WITH parts AS (
        SELECT c.id AS client_id,
               c.code AS client,
               c.name AS name,
               count(a.id) AS aliquots
        FROM sample_aliquots a
        JOIN samples s ON s.id = a.sample_id
        JOIN clients c ON c.id = s.client_id
        WHERE substr(a.created_at, 1, 10) BETWEEN ? AND ?
          AND (? IS NULL OR s.client_id = ?)
        GROUP BY c.id
    ),
    used AS (
        SELECT c.id AS client_id, count(DISTINCT t.aliquot_id) AS used
        FROM sample_tests t
        JOIN samples s ON s.id = t.sample_id
        JOIN clients c ON c.id = s.client_id
        WHERE t.aliquot_id IS NOT NULL
          AND substr(t.ordered_at, 1, 10) BETWEEN ? AND ?
        GROUP BY c.id
    )
    SELECT parts.client AS client,
           parts.name AS name,
           parts.aliquots AS aliquots,
           coalesce(used.used, 0) AS used
    FROM parts
    LEFT JOIN used ON used.client_id = parts.client_id
    ORDER BY parts.client
"""


def aliquot_gap(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client: the aliquots prepared, the ones a test names, and the unused share."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    rows: list[dict[str, Any]] = []
    for row in database.query_all(GAP_SQL, (start, end, client_id, client_id, start, end)):
        aliquots = int(str(row["aliquots"] or 0))
        used = int(str(row["used"] or 0))
        unused = max(0, aliquots - used)
        rows.append(
            {
                "client": str(row["client"]),
                "name": str(row["name"]),
                "aliquots": aliquots,
                "used": used,
                "unused": unused,
                "unused_bp": 10_000 * unused // aliquots if aliquots else 0,
            }
        )
    return sorted(rows, key=lambda item: (-int(item["unused"]), str(item["client"])))
