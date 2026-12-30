"""Every reason a sample was turned away, not only the top one.

The rules worth testing are that each reason carries its own share of the month, that a rejection
with no reason recorded is kept, and that a sample that was accepted is not counted.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.rejections import rejection_reasons

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _sample(
    database: Database, *, suffix: str, reason: str | None, status: str = "rejected"
) -> None:
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            rejection_reason, created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-10-01', '2026-10-02T09:00:00Z', 1, ?, ?, ?, ?)
        """,
        (
            new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            f"S-{suffix}",
            CLIENT,
            status,
            reason,
            NOW,
            NOW,
        ),
    )


def test_each_reason_carries_its_share(database: Database) -> None:
    _sample(database, suffix="a", reason="unsealed")
    _sample(database, suffix="b", reason="unsealed")
    _sample(database, suffix="c", reason="wrong bottle")
    rows = rejection_reasons(database, since="2026-10-01", until="2026-10-31")
    assert [(row["reason"], row["rejected"], row["share_bp"]) for row in rows] == [
        ("unsealed", 2, 6_666),
        ("wrong bottle", 1, 3_333),
    ]


def test_a_rejection_with_no_reason_is_kept(database: Database) -> None:
    _sample(database, suffix="d", reason=None)
    rows = rejection_reasons(database, since="2026-10-01", until="2026-10-31")
    assert [(row["reason"], row["share_bp"]) for row in rows] == [("not recorded", 10_000)]


def test_a_sample_that_was_not_rejected_is_not_counted(database: Database) -> None:
    _sample(database, suffix="e", reason="unsealed", status="received")
    assert rejection_reasons(database, since="2026-10-01", until="2026-10-31") == []
