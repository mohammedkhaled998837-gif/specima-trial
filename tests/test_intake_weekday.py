"""Which day of the week brings the samples in."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.db import Database
from specima.store.intake_weekday import intake_weekday


@pytest.fixture
def bench(database: Database) -> Database:
    for index, day in enumerate(["2026-03-02", "2026-03-02", "2026-03-04"], start=1):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, 'soil', ?, ?, 'received', ?, ?)
            """,
            (
                f"smp-iw-{index}",
                f"S-IW{index}",
                CLIENT,
                f"{day}T07:00:00Z",
                f"{day}T09:00:00Z",
                f"{day}T09:00:00Z",
                f"{day}T09:00:00Z",
            ),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'ordered', ?, ?, 3300, 0)
            """,
            (
                f"tst-iw-{index}",
                f"smp-iw-{index}",
                METHOD_ANALYTE,
                f"{day}T09:00:00Z",
                f"{day}T21:00:00Z",
            ),
        )
    return database


def test_the_week_is_counted_from_monday(bench: Database) -> None:
    rows = intake_weekday(bench, since="2026-03-01", until="2026-03-31")
    assert [row["weekday"] for row in rows] == ["Monday", "Wednesday"]
    assert rows[0]["samples"] == 2
    assert rows[0]["tests"] == 2
    assert rows[0]["share_bp"] == 6666
    assert rows[1]["share_bp"] == 3333


def test_a_window_with_no_intake_is_empty(bench: Database) -> None:
    assert intake_weekday(bench, since="2026-11-01", until="2026-11-30") == []
