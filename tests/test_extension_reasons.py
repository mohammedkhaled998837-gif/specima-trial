"""Why the bench asked for more hold time.

The rules worth testing are that the reason is the one typed on the request, that the share granted
is of that reason's own requests, and that a refused reason still reports its hours asked.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.hold_extensions_report import hold_extension_reasons

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _extension(database: Database, *, suffix: str, reason: str, status: str, hours: int) -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', '2026-10-01', '2026-10-01', 1, 'received', ?, ?)
        """,
        (sample, f"S-{suffix}", CLIENT, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'scheduled', '2026-10-01', '2026-10-08', 1000, 0)
        """,
        (test, sample, METHOD_ANALYTE),
    )
    database.execute(
        """
        INSERT INTO hold_extensions (
            id, sample_test_id, requested_hours, reason, requested_at, requested_by, status
        ) VALUES (?, ?, ?, ?, '2026-10-05T09:00:00Z', 'nour', ?)
        """,
        (
            new_id("hex", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            test,
            hours,
            reason,
            status,
        ),
    )


def test_a_reason_carries_its_own_share(database: Database) -> None:
    _extension(database, suffix="a", reason="instrument down", status="approved", hours=24)
    _extension(database, suffix="b", reason="instrument down", status="refused", hours=48)
    _extension(database, suffix="c", reason="courier late", status="approved", hours=12)
    rows = hold_extension_reasons(database, since="2026-10-01", until="2026-10-31")
    seen = [(row["reason"], row["requested"], row["approved"], row["granted_bp"]) for row in rows]
    assert seen == [("instrument down", 2, 1, 5_000), ("courier late", 1, 1, 10_000)]


def test_the_hours_asked_are_counted_whether_granted_or_not(database: Database) -> None:
    _extension(database, suffix="d", reason="rework", status="refused", hours=72)
    rows = hold_extension_reasons(database, since="2026-10-01", until="2026-10-31")
    assert [(row["hours_asked"], row["granted_bp"]) for row in rows] == [(72, 0)]
