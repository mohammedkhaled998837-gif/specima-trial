"""Which day of the week the bench's promises fall on."""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.db import Database
from specima.store.due_weekday import due_weekday


def _test(database: Database, index: int, due_at: str, status: str = "ordered") -> None:
    stamp = "2026-03-01T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES (?, ?, ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (f"s-dw-{index}", f"S-DW{index}", CLIENT, stamp, stamp, stamp, stamp),
    )
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents)
        VALUES (?, ?, ?, ?, ?, ?, 2500)
        """,
        (f"t-dw-{index}", f"s-dw-{index}", METHOD_ANALYTE, status, stamp, due_at),
    )


def test_the_week_is_read_in_order(database: Database) -> None:
    _test(database, 1, "2026-03-16T08:00:00Z")
    _test(database, 2, "2026-03-16T08:00:00Z")
    _test(database, 3, "2026-03-20T08:00:00Z")
    rows = due_weekday(database, since="2026-03-01", until="2026-03-31")
    assert [row["weekday"] for row in rows] == ["Monday", "Friday"]
    assert rows[0]["tests"] == 2
    assert rows[0]["share_bp"] == 6666
    assert rows[1]["samples"] == 1


def test_a_cancelled_test_is_not_a_promise(database: Database) -> None:
    _test(database, 1, "2026-03-16T08:00:00Z")
    _test(database, 2, "2026-03-17T08:00:00Z", status="cancelled")
    rows = due_weekday(database, since="2026-03-01", until="2026-03-31")
    assert [row["weekday"] for row in rows] == ["Monday"]
