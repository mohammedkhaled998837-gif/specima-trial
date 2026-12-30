"""What an average sample is worth to each account, month by month.

Three rules carry the report: a cancelled test carries no value, a sample with no tests still counts
as a sample, and the value per sample is the month's ordered value over the month's samples.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.sample_value import sample_value

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _sample(database: Database, *, suffix: str, collected: str, client_id: str = CLIENT) -> str:
    ident = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, ?, ?, 'drinking_water', ?, 'registered', ?, ?)
        """,
        (ident, f"S-{suffix}", client_id, collected, NOW, NOW),
    )
    return ident


def _test(
    database: Database, *, sample_id: str, suffix: str, price: int, status: str = "ordered"
) -> None:
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, '2026-02-10T08:00:00Z', '2026-02-20T08:00:00Z', ?, 0)
        """,
        (f"tst-{suffix}", sample_id, METHOD_ANALYTE, status, price),
    )


def test_the_value_per_sample_is_the_month_over_its_samples(database: Database) -> None:
    first = _sample(database, suffix="a", collected="2026-02-05T08:00:00Z")
    _sample(database, suffix="b", collected="2026-02-06T08:00:00Z")
    _test(database, sample_id=first, suffix="1", price=6_000)
    rows = sample_value(database, since="2026-02-01", until="2026-02-28")
    assert [
        (row["samples"], row["value_cents"], row["value_per_sample_cents"]) for row in rows
    ] == [(2, 6_000, 3_000)]


def test_a_cancelled_test_carries_no_value(database: Database) -> None:
    first = _sample(database, suffix="c", collected="2026-02-05T08:00:00Z")
    _test(database, sample_id=first, suffix="2", price=6_000, status="cancelled")
    rows = sample_value(database, since="2026-02-01", until="2026-02-28")
    assert [(row["tests"], row["value_cents"]) for row in rows] == [(0, 0)]


def test_each_account_keeps_its_own_month(database: Database) -> None:
    second = ClientRepository(database).create(actor="nour", code="SV-2", name="Second Ltd")
    _sample(database, suffix="d", collected="2026-02-05T08:00:00Z")
    _sample(database, suffix="e", collected="2026-02-06T08:00:00Z", client_id=second.id)
    rows = sample_value(database, since="2026-02-01", until="2026-02-28")
    assert [row["client"] for row in rows] == ["NW-1", "SV-2"]


def test_a_month_without_samples_says_nothing(database: Database) -> None:
    assert sample_value(database, since="2026-08-01", until="2026-08-31") == []
