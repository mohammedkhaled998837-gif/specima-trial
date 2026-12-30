"""What each client sends, matrix by matrix."""

from __future__ import annotations

from lab_setup import CLIENT
from specima.store.client_matrix import client_matrix
from specima.store.db import Database


def test_each_matrix_is_a_share_of_the_clients_samples(database: Database) -> None:
    for index, matrix in enumerate(("drinking_water",) * 3 + ("soil",), start=1):
        stamp = f"2026-03-{index + 1:02d}T08:00:00Z"
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'received', ?, ?)
            """,
            (f"s-cm-{index}", f"S-CM{index}", CLIENT, matrix, stamp, stamp, stamp, stamp),
        )
    rows = client_matrix(database, since="2026-03-01", until="2026-03-31")
    assert [row["matrix"] for row in rows] == ["drinking_water", "soil"]
    assert rows[0]["samples"] == 3
    assert rows[0]["share_bp"] == 7500
    assert rows[1]["share_bp"] == 2500
    assert rows[0]["client"] == "NW-1"


def test_a_client_with_no_sample_is_not_listed(database: Database) -> None:
    assert client_matrix(database, since="2026-03-01", until="2026-03-31") == []
