"""Which analytes the bench measures, and what each one earned."""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.analyte_mix import analyte_mix
from specima.store.db import Database
from specima.store.testing import TestRepository


def _sample(database: Database, index: int) -> str:
    stamp = f"2026-03-1{index}T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES (?, ?, ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (f"s-am-{index}", f"S-AM{index}", CLIENT, stamp, stamp, stamp, stamp),
    )
    return f"s-am-{index}"


def test_each_analyte_is_a_share_of_the_billing(database: Database) -> None:
    repo = TestRepository(database)
    for index in (1, 2):
        repo.order_test(
            actor="nour", sample_id=_sample(database, index), method_analyte_id=METHOD_ANALYTE
        )
    rows = analyte_mix(database, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["analyte"] == "NO3"
    assert rows[0]["name"] == "Nitrate"
    assert rows[0]["method"] == "IC-NO3"
    assert rows[0]["tests"] == 2
    assert rows[0]["samples"] == 2


def test_a_window_with_no_order_is_empty(database: Database) -> None:
    assert analyte_mix(database, since="2026-09-01", until="2026-09-30") == []
