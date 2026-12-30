"""Container mix: what the samples arrived in.

The rules worth testing are that each kind carries its share of the month, that a container with no
preservative is counted as bare, and that a sample with no receipt date is not counted at all.
"""

from __future__ import annotations

from lab_setup import CLIENT, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.container_mix import container_mix
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _sample(database: Database, *, suffix: str, received: str | None) -> str:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', '2026-10-01', ?, 1, 'received', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, received, NOW, NOW),
    )
    return sample


def _container(
    database: Database, sample: str, *, suffix: str, kind: str, preservative: str | None
) -> None:
    database.execute(
        """
        INSERT INTO containers (id, sample_id, kind, preservative, volume_ml, created_at)
        VALUES (?, ?, ?, ?, 500, ?)
        """,
        (
            new_id("cnt", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            sample,
            kind,
            preservative,
            NOW,
        ),
    )


def test_each_kind_carries_its_share(database: Database) -> None:
    sample = _sample(database, suffix="a", received="2026-10-02T09:00:00Z")
    _container(database, sample, suffix="a", kind="bottle", preservative="HNO3")
    _container(database, sample, suffix="b", kind="bottle", preservative="HNO3")
    _container(database, sample, suffix="c", kind="bag", preservative=None)
    rows = container_mix(database, since="2026-10-01", until="2026-10-31")
    assert [(row["kind"], row["containers"], row["bare"], row["share_bp"]) for row in rows] == [
        ("bottle", 2, 0, 6_666),
        ("bag", 1, 1, 3_333),
    ]


def test_a_sample_with_no_receipt_is_not_counted(database: Database) -> None:
    sample = _sample(database, suffix="b", received=None)
    _container(database, sample, suffix="d", kind="bottle", preservative=None)
    assert container_mix(database, since="2026-10-01", until="2026-10-31") == []
