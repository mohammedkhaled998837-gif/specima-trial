"""What each client actually sends, matrix by matrix.

`report matrix-mix` says what the whole laboratory took in, and `report client-lifetime` says what a
client has been worth since the first sample. Neither answers the question asked when an account is
renegotiated: this client sends drinking water and nothing else, that one sends soil that carries
six tests a bottle. Read per client the matrix is a shape, and the shape decides what a price per
test really means to them.

Each row is one client and one matrix over the samples received in the window: how many arrived,
how many tests they carried, and the matrix's share of that client's samples in basis points. A
client whose work is all one matrix reads as one row at ten thousand, which is itself the finding.
Rows come client by client, the largest pile first inside each.
"""

from typing import Any

from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports import day_window

MATRIX_SQL = """
    SELECT c.code AS client,
           c.name AS name,
           s.matrix AS matrix,
           count(DISTINCT s.id) AS samples,
           count(t.id) AS tests
    FROM samples s
    JOIN clients c ON c.id = s.client_id
    LEFT JOIN sample_tests t ON t.sample_id = s.id
    WHERE s.received_at IS NOT NULL
      AND substr(s.received_at, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR s.client_id = ?)
    GROUP BY c.id, s.matrix
    ORDER BY c.code, samples DESC, s.matrix
"""


def client_matrix(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Per client and matrix: the samples received, the tests they carried, and the share."""
    start, end = day_window(since, until)
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    totals: dict[str, int] = {}
    collected: list[dict[str, Any]] = []
    for row in database.query_all(MATRIX_SQL, (start, end, client_id, client_id)):
        client = str(row["client"])
        samples = int(str(row["samples"] or 0))
        totals[client] = totals.get(client, 0) + samples
        collected.append(
            {
                "client": client,
                "name": str(row["name"]),
                "matrix": str(row["matrix"]),
                "samples": samples,
                "tests": int(str(row["tests"] or 0)),
            }
        )
    rows: list[dict[str, Any]] = []
    for item in collected:
        total = totals[str(item["client"])]
        rows.append(
            {
                **item,
                "share_bp": 10_000 * int(item["samples"]) // total if total else 0,
            }
        )
    return sorted(rows, key=lambda item: (str(item["client"]), -int(item["samples"])))
