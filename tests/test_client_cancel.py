"""How much of each client's ordered work gets called off."""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.client_cancel import client_cancel
from specima.store.db import Database


def _test(database: Database, index: int, status: str) -> None:
    stamp = "2026-03-10T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES (?, ?, ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (f"s-cc-{index}", f"S-CC{index}", CLIENT, stamp, stamp, stamp, stamp),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, cancelled_reason)
        VALUES (?, ?, ?, ?, ?, '2026-03-12T08:00:00Z', 2500, ?)
        """,
        (
            f"t-cc-{index}",
            f"s-cc-{index}",
            METHOD_ANALYTE,
            status,
            stamp,
            "client changed their mind" if status == "cancelled" else None,
        ),
    )


def test_the_share_is_read_per_client(database: Database) -> None:
    _test(database, 1, "ordered")
    _test(database, 2, "cancelled")
    _test(database, 3, "cancelled")
    _test(database, 4, "released")
    rows = client_cancel(database, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["tests"] == 4
    assert rows[0]["cancelled"] == 2
    assert rows[0]["cancel_bp"] == 5000
    assert rows[0]["lost_cents"] == 5000


def test_a_window_with_no_order_is_empty(database: Database) -> None:
    assert client_cancel(database, since="2026-09-01", until="2026-09-30") == []
