"""Aliquot usage: whether the parts a sample was split into were ever used.

The rules worth testing are that a cancelled test does not count as using its aliquot, that an
aliquot with no test at all is unused, and that the share is of the month's aliquots.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.aliquot_usage import aliquot_usage
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _sample(database: Database, suffix: str) -> str:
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
    return sample


def _aliquot(database: Database, sample: str, suffix: str) -> str:
    aliquot = new_id("alq", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO sample_aliquots (id, sample_id, label, volume_ml, created_at, created_by)
        VALUES (?, ?, ?, '50', ?, 'nour')
        """,
        (aliquot, sample, f"A-{suffix}", NOW),
    )
    return aliquot


def _test(database: Database, sample: str, aliquot: str | None, suffix: str, status: str) -> None:
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush,
            aliquot_id
        ) VALUES (?, ?, ?, ?, '2026-10-02T09:00:00Z', '2026-10-09', 1000, 0, ?)
        """,
        (
            new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            sample,
            METHOD_ANALYTE,
            status,
            aliquot,
        ),
    )


def test_the_month_counts_the_split_and_the_used_parts(database: Database) -> None:
    sample = _sample(database, "a")
    first = _aliquot(database, sample, "a")
    _aliquot(database, sample, "b")
    _test(database, sample, first, "a", "ordered")
    rows = aliquot_usage(database, since="2026-10-01", until="2026-10-31")
    assert [
        (row["samples"], row["aliquots"], row["used"], row["unused"], row["unused_bp"])
        for row in rows
    ] == [(1, 2, 1, 1, 5_000)]


def test_a_cancelled_test_does_not_use_its_aliquot(database: Database) -> None:
    sample = _sample(database, "b")
    aliquot = _aliquot(database, sample, "c")
    _test(database, sample, aliquot, "d", "cancelled")
    rows = aliquot_usage(database, since="2026-10-01", until="2026-10-31")
    assert [(row["used"], row["unused"], row["unused_bp"]) for row in rows] == [(0, 1, 10_000)]


def test_a_window_with_no_split_is_empty(database: Database) -> None:
    assert aliquot_usage(database, since="2026-11-01", until="2026-11-30") == []
