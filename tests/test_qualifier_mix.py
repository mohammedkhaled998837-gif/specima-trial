"""How much of each method's output is a qualifier."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.db import Database
from specima.store.qualifier_mix import qualifier_mix


@pytest.fixture
def bench(database: Database) -> Database:
    for index, (qualifier, dilution) in enumerate(
        [("non_detect", 1), ("non_detect", 1), ("estimated", 5), ("none", 1)], start=1
    ):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                                 updated_at)
            VALUES (?, ?, ?, 'groundwater', '2026-03-14T07:00:00Z', 'resulted',
                    '2026-03-14T07:00:00Z', '2026-03-14T07:00:00Z')
            """,
            (f"smp-qm-{index}", f"S-QM{index}", CLIENT),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'resulted', '2026-03-14T08:00:00Z', '2026-03-17T08:00:00Z', 3300, 0)
            """,
            (f"tst-qm-{index}", f"smp-qm-{index}", METHOD_ANALYTE),
        )
        database.execute(
            """
            INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                                 entered_by, status, verified_at, verified_by)
            VALUES (?, ?, '1.0', ?, ?, '2026-03-15T08:00:00Z', 'hala', 'verified',
                    '2026-03-15T10:00:00Z', 'omar')
            """,
            (f"res-qm-{index}", f"tst-qm-{index}", qualifier, dilution),
        )
    return database


def test_the_qualifiers_are_counted(bench: Database) -> None:
    rows = qualifier_mix(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["results"] == 4
    assert row["non_detect"] == 2
    assert row["estimated"] == 1
    assert row["rejected"] == 0
    assert row["diluted"] == 1
    assert row["non_detect_bp"] == 5000


def test_a_window_with_no_results_is_empty(bench: Database) -> None:
    assert qualifier_mix(bench, since="2026-07-01", until="2026-07-31") == []
