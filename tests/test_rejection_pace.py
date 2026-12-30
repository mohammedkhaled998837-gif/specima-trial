"""Whether the laboratory is losing more work to rejections than a year ago."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.store.db import Database
from specima.store.rejection_pace import rejection_pace

NOW = format_instant(START)


def _sample(database: Database, *, suffix: str, collected: str, rejected: bool, cents: int) -> None:
    sample = f"smp-rjp-{suffix}"
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', ?, ?, ?, ?)
        """,
        (
            sample,
            f"S-RJP{suffix}",
            CLIENT,
            collected,
            "rejected" if rejected else "released",
            NOW,
            NOW,
        ),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'ordered', ?, ?, ?, 0)
        """,
        (f"tst-rjp-{suffix}", sample, METHOD_ANALYTE, collected, collected, cents),
    )


@pytest.fixture
def bench(database: Database) -> Database:
    _sample(database, suffix="a", collected="2025-03-05T08:00:00Z", rejected=True, cents=2000)
    _sample(database, suffix="b", collected="2026-03-05T08:00:00Z", rejected=True, cents=3000)
    return database


def test_the_loss_is_read_against_the_same_month_last_year(bench: Database) -> None:
    rows = rejection_pace(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    assert rows[0]["month"] == "2026-03"
    assert rows[0]["rejected_samples"] == 1
    assert rows[0]["lost_cents"] == 3000
    assert rows[0]["prior_cents"] == 2000
    assert rows[0]["change_bp"] == 5000


def test_a_month_that_lost_nothing_last_year_has_no_change(bench: Database) -> None:
    _sample(bench, suffix="c", collected="2026-06-05T08:00:00Z", rejected=True, cents=900)
    rows = rejection_pace(bench, since="2026-06-01", until="2026-06-30")
    assert rows[0]["prior_cents"] == 0
    assert "change_bp" not in rows[0]


def test_a_window_without_samples_has_no_rows(bench: Database) -> None:
    assert rejection_pace(bench, since="2026-09-01", until="2026-09-30") == []
