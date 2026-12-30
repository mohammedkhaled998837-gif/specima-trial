"""Intake quality: what arrived, what was turned away, and why.

The rules worth testing are that the month is the month of receipt, that the rejection rate is
counted against what arrived in the same month, and that the reason named is the one that
accounts for most of that month's rejections.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.rejections import intake_quality

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _sample(
    database: Database,
    *,
    suffix: str,
    received: str,
    status: str = "released",
    reason: str | None = None,
) -> None:
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            rejection_reason, created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', ?, ?, 1, ?, ?, ?, ?)
        """,
        (
            new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"S-{suffix}",
            CLIENT,
            received,
            received,
            status,
            reason,
            NOW,
            NOW,
        ),
    )


def test_a_month_counts_what_arrived_and_what_was_turned_away(database: Database) -> None:
    _sample(database, suffix="a", received="2026-04-02")
    _sample(database, suffix="b", received="2026-04-03", status="rejected", reason="broken seal")
    _sample(database, suffix="c", received="2026-04-04")
    _sample(database, suffix="d", received="2026-04-05")
    rows = intake_quality(database, since="2026-04-01", until="2026-04-30")
    assert [
        (row["month"], row["received"], row["rejected"], row["rejection_bp"]) for row in rows
    ] == [("2026-04", 4, 1, 2_500)]


def test_the_reason_named_is_the_most_common_one(database: Database) -> None:
    _sample(database, suffix="e", received="2026-04-02", status="rejected", reason="late arrival")
    _sample(database, suffix="f", received="2026-04-03", status="rejected", reason="broken seal")
    _sample(database, suffix="g", received="2026-04-04", status="rejected", reason="broken seal")
    rows = intake_quality(database, since="2026-04-01", until="2026-04-30")
    assert [(row["top_reason"], row["top_reason_count"]) for row in rows] == [("broken seal", 2)]


def test_a_month_without_rejections_says_so(database: Database) -> None:
    _sample(database, suffix="h", received="2026-04-02")
    rows = intake_quality(database, since="2026-04-01", until="2026-04-30")
    assert [(row["rejected"], row["rejection_bp"], row["top_reason"]) for row in rows] == [
        (0, 0, "")
    ]


def test_a_sample_that_never_arrived_is_not_in_the_intake(database: Database) -> None:
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, 'S-i', ?, 'soil', ?, NULL, 1, 'registered', ?, ?)
        """,
        (
            new_id("smp", clock=CLOCK, random_source=lambda _: b"\x07" * 10),
            CLIENT,
            NOW,
            NOW,
            NOW,
        ),
    )
    assert intake_quality(database, since="2026-04-01", until="2026-04-30") == []
