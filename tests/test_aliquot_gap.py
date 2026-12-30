"""The parts a sample was split into that no test ever used."""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.aliquot_gap import aliquot_gap
from specima.store.db import Database


def _sample(database: Database) -> str:
    stamp = "2026-03-10T08:00:00Z"
    database.execute(
        """
        INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                             created_at, updated_at)
        VALUES ('s-ag-1', 'S-AG1', ?, 'groundwater', ?, ?, 'received', ?, ?)
        """,
        (CLIENT, stamp, stamp, stamp, stamp),
    )
    return "s-ag-1"


def _aliquot(database: Database, index: int) -> str:
    database.execute(
        """
        INSERT INTO sample_aliquots (id, sample_id, label, volume_ml, created_at, created_by)
        VALUES (?, 's-ag-1', ?, '50', '2026-03-10T09:00:00Z', 'hala')
        """,
        (f"al-ag-{index}", f"A-{index}"),
    )
    return f"al-ag-{index}"


def test_the_unused_parts_are_counted_per_client(database: Database) -> None:
    _sample(database)
    first = _aliquot(database, 1)
    _aliquot(database, 2)
    _aliquot(database, 3)
    database.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, aliquot_id)
        VALUES ('t-ag-1', 's-ag-1', ?, 'ordered', '2026-03-10T10:00:00Z',
                '2026-03-12T10:00:00Z', 2500, ?)
        """,
        (METHOD_ANALYTE, first),
    )
    rows = aliquot_gap(database, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["aliquots"] == 3
    assert rows[0]["used"] == 1
    assert rows[0]["unused"] == 2
    assert rows[0]["unused_bp"] == 6666


def test_a_window_with_no_split_is_empty(database: Database) -> None:
    assert aliquot_gap(database, since="2026-09-01", until="2026-09-30") == []
