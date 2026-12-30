"""The throughput report counts three things by the month they happened in.

The numbers come from three tables with three different date columns, so what is
worth testing is that a month with only one kind of activity still appears, and that
a client filter narrows all three counts rather than one.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.volume import volume

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
OTHER = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x09" * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    for client_id, code in ((CLIENT, "NW-1"), (OTHER, "SV-1")):
        handle.execute(
            "INSERT INTO clients (id, code, name, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (client_id, code, code, format_instant(START), format_instant(START)),
        )
    for index, (client_id, collected) in enumerate(
        (
            (CLIENT, "2026-02-03T07:00:00Z"),
            (CLIENT, "2026-02-20T07:00:00Z"),
            (OTHER, "2026-03-02T07:00:00Z"),
        )
    ):
        handle.execute(
            """
            INSERT INTO samples (
                id, code, client_id, matrix, collected_at, status, created_at, updated_at
            ) VALUES (?, ?, ?, 'soil', ?, 'registered', ?, ?)
            """,
            (
                f"smp_volume_{index}",
                f"NW-{index + 1:04d}",
                client_id,
                collected,
                format_instant(START),
                format_instant(START),
            ),
        )
    yield handle
    handle.close()


def test_each_month_carries_the_samples_collected_in_it(database: Database) -> None:
    rows = volume(database, since="2026-01-01T00:00:00Z", until="2026-06-01T00:00:00Z")
    assert [(row["month"], row["samples"]) for row in rows] == [
        ("2026-02", 2),
        ("2026-03", 1),
    ]
    assert all(row["tests"] == 0 and row["released"] == 0 for row in rows)


def test_one_clients_share_is_a_subset_of_the_whole(database: Database) -> None:
    everything = volume(database, since="2026-01-01T00:00:00Z", until="2026-06-01T00:00:00Z")
    mine = volume(
        database, since="2026-01-01T00:00:00Z", until="2026-06-01T00:00:00Z", client_id=CLIENT
    )
    assert [(row["month"], row["samples"]) for row in mine] == [("2026-02", 2)]
    assert sum(row["samples"] for row in mine) < sum(row["samples"] for row in everything)
    assert (
        volume(
            database,
            since="2026-01-01T00:00:00Z",
            until="2026-06-01T00:00:00Z",
            client_id="clt_none",
        )
        == []
    )


def test_a_window_that_ends_before_it_starts_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="must end after it starts"):
        volume(database, since="2026-06-01T00:00:00Z", until="2026-01-01T00:00:00Z")
