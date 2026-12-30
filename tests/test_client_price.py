"""What each client pays per test.

The rules worth testing are that the mean is over the client's own tests, that a cancelled test is
left out, and that narrowing to one client keeps only that client's rows.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.client_price import client_price
from specima.store.clients import ClientRepository
from specima.store.db import Database

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _test(
    database: Database, *, suffix: str, price: int, client: str, status: str = "ordered"
) -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, ?, ?, 'groundwater', '2026-10-01', '2026-10-01', 1, 'received', ?, ?)
        """,
        (sample, f"S-{suffix}", client, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, ?, '2026-10-02T09:00:00Z', '2026-10-09', ?, 0)
        """,
        (
            new_id("tst", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10]),
            sample,
            METHOD_ANALYTE,
            status,
            price,
        ),
    )


def test_the_mean_is_over_the_clients_own_tests(database: Database) -> None:
    _test(database, suffix="a", price=3_000, client=CLIENT)
    _test(database, suffix="b", price=5_000, client=CLIENT)
    rows = client_price(database, since="2026-10-01", until="2026-10-31")
    assert [(row["tests"], row["ordered_cents"], row["mean_cents"]) for row in rows] == [
        (2, 8_000, 4_000)
    ]


def test_a_cancelled_test_is_left_out(database: Database) -> None:
    _test(database, suffix="c", price=9_000, client=CLIENT, status="cancelled")
    assert client_price(database, since="2026-10-01", until="2026-10-31") == []


def test_narrowing_keeps_only_one_client(database: Database) -> None:
    other = ClientRepository(database).create(actor="nour", code="PR-1", name="Price Ltd")
    _test(database, suffix="d", price=1_000, client=CLIENT)
    _test(database, suffix="e", price=7_000, client=other.id)
    rows = client_price(database, since="2026-10-01", until="2026-10-31", client_code="PR-1")
    assert [(row["client"], row["mean_cents"]) for row in rows] == [("PR-1", 7_000)]
