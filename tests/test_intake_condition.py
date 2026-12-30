"""How many samples arrived in a fit state to be tested."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT
from specima.store.db import Database
from specima.store.intake_condition import intake_condition


@pytest.fixture
def bench(database: Database) -> Database:
    rows = [
        ("smp-ic-1", "S-IC1", "12.5", 1, "received"),
        ("smp-ic-2", "S-IC2", None, 1, "received"),
        ("smp-ic-3", "S-IC3", "8.0", 0, "received"),
        ("smp-ic-4", "S-IC4", None, 0, "rejected"),
    ]
    for sample_id, code, temperature, sealed, status in rows:
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at,
                                 temperature_c, sealed, status, created_at, updated_at)
            VALUES (?, ?, ?, 'soil', '2026-03-01T07:00:00Z', '2026-03-02T09:00:00Z', ?, ?, ?,
                    '2026-03-02T09:00:00Z', '2026-03-02T09:00:00Z')
            """,
            (sample_id, code, CLIENT, temperature, sealed, status),
        )
    return database


def test_the_conditions_are_counted(bench: Database) -> None:
    rows = intake_condition(bench, since="2026-03-02", until="2026-03-02")
    assert len(rows) == 1
    row = rows[0]
    assert row["client"] == "NW-1"
    assert row["samples"] == 4
    assert row["temp_missing"] == 2
    assert row["unsealed"] == 2
    assert row["rejected"] == 1
    assert row["flagged"] == 3
    assert row["flagged_bp"] == 7500


def test_a_window_with_no_intake_is_empty(bench: Database) -> None:
    assert intake_condition(bench, since="2026-04-01", until="2026-04-30") == []
