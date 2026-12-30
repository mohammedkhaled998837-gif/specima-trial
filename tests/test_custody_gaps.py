"""The samples whose chain of custody has no receipt on it."""

from __future__ import annotations

import pytest

from lab_setup import CLIENT
from specima.store.custody_gaps import custody_gaps
from specima.store.db import Database


@pytest.fixture
def bench(database: Database) -> Database:
    for suffix, status in (("1", "released"), ("2", "in_testing"), ("3", "rejected")):
        database.execute(
            """
            INSERT INTO samples (id, code, client_id, matrix, collected_at, status, created_at,
                                 updated_at)
            VALUES (?, ?, ?, 'groundwater', '2026-03-14T07:00:00Z', ?, '2026-03-14T07:00:00Z',
                    '2026-03-14T07:00:00Z')
            """,
            (f"smp-cg-{suffix}", f"S-CG{suffix}", CLIENT, status),
        )
    database.execute(
        """
        INSERT INTO custody_events (id, sample_id, at, actor, action, counterparty, note)
        VALUES ('cst-cg-1', 'smp-cg-2', '2026-03-14T09:00:00Z', 'nour', 'stored', NULL, NULL)
        """
    )
    return database


def test_a_sample_with_no_receipt_is_reported(bench: Database) -> None:
    rows = custody_gaps(bench, since="2026-03-01", until="2026-03-31")
    assert [row["sample"] for row in rows] == ["S-CG1", "S-CG2"]


def test_the_released_one_comes_first(bench: Database) -> None:
    rows = custody_gaps(bench, since="2026-03-01", until="2026-03-31")
    assert rows[0]["status"] == "released"


def test_the_trail_says_whether_anything_was_written(bench: Database) -> None:
    rows = custody_gaps(bench, since="2026-03-01", until="2026-03-31")
    by_sample = {row["sample"]: row for row in rows}
    assert by_sample["S-CG1"]["trail"] == "no custody entry"
    assert by_sample["S-CG2"]["trail"] == "1 entries, no receipt"


def test_a_sample_with_a_receipt_is_not_reported(bench: Database) -> None:
    bench.execute(
        """
        INSERT INTO custody_events (id, sample_id, at, actor, action, counterparty, note)
        VALUES ('cst-cg-2', 'smp-cg-1', '2026-03-14T08:00:00Z', 'nour', 'received', 'driver', NULL)
        """
    )
    rows = custody_gaps(bench, since="2026-03-01", until="2026-03-31")
    assert "S-CG1" not in [row["sample"] for row in rows]


def test_a_rejected_sample_is_out_of_scope(bench: Database) -> None:
    rows = custody_gaps(bench, since="2026-03-01", until="2026-03-31")
    assert "S-CG3" not in [row["sample"] for row in rows]
