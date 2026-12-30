"""Whether each client's work is coming back faster or slower."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE
from specima.store.client_turnaround_drift import client_turnaround_drift
from specima.store.db import Database


@pytest.fixture
def bench(database: Database) -> Database:
    plan = [
        ("smp-ctd-1", "S-CTD1", "2026-03-01", "2026-03-03"),
        ("smp-ctd-2", "S-CTD2", "2026-02-01", "2026-02-02"),
    ]
    for index, (sample_id, code, received, verified) in enumerate(plan, start=1):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, received_at, status,
                                 created_at, updated_at)
            VALUES (?, ?, ?, 'soil', ?, ?, 'verified', ?, ?)
            """,
            (
                sample_id,
                code,
                CLIENT,
                f"{received}T07:00:00Z",
                f"{received}T09:00:00Z",
                f"{received}T09:00:00Z",
                f"{received}T09:00:00Z",
            ),
        )
        database.execute(
            """
            INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                      price_cents, rush)
            VALUES (?, ?, ?, 'resulted', ?, ?, 3300, 0)
            """,
            (
                f"tst-ctd-{index}",
                sample_id,
                METHOD_ANALYTE,
                f"{received}T09:00:00Z",
                f"{verified}T09:00:00Z",
            ),
        )
        database.execute(
            """
            INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                                 entered_by, status, verified_at, verified_by)
            VALUES (?, ?, '1.0', 'none', 1, ?, 'hala', 'verified', ?, 'omar')
            """,
            (
                f"res-ctd-{index}",
                f"tst-ctd-{index}",
                f"{verified}T09:00:00Z",
                f"{verified}T10:00:00Z",
            ),
        )
    return database


def test_the_change_is_measured_against_the_period_before(bench: Database) -> None:
    rows = client_turnaround_drift(bench, since="2026-03-01", until="2026-03-31")
    assert len(rows) == 1
    row = rows[0]
    assert row["client"] == "NW-1"
    assert row["samples"] == 1
    assert row["mean_days"] == 2.0
    assert row["prior_mean_days"] == 1.0
    assert row["change_tenths"] == 10


def test_a_window_with_no_checks_is_empty(bench: Database) -> None:
    assert client_turnaround_drift(bench, since="2026-09-01", until="2026-09-30") == []
