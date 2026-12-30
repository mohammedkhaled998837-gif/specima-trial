"""The custody trail, and the audit that says where it does not hold up."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError
from specima.ids import new_id
from specima.store.certificate import custody_note
from specima.store.custody import CustodyRepository, custody_gaps
from specima.store.db import Database
from specima.store.migrations import apply_migrations

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
WINDOW = {"since": "2026-01-01T00:00:00Z", "until": "2027-01-01T00:00:00Z"}


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    _seed(handle)
    yield handle
    handle.close()


def _seed(database: Database) -> None:
    now = format_instant(START)
    client_id = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
    database.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (client_id, now, now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'received', ?, ?)
        """,
        (new_id("smp", clock=CLOCK, random_source=lambda n: b"\x02" * n), client_id, now, now),
    )


def _sample_id(database: Database) -> str:
    row = database.query_one("SELECT id FROM samples WHERE code = 'NW-0001'")
    assert row is not None
    return str(row["id"])


def test_a_sample_with_no_custody_entry_is_a_gap(database: Database) -> None:
    gaps = custody_gaps(database, **WINDOW)
    assert [(row["sample"], row["problem"]) for row in gaps] == [("NW-0001", "no custody entry")]
    assert gaps[0]["events"] == 0


def test_a_receipt_closes_the_gap(database: Database) -> None:
    repository = CustodyRepository(database)
    sample_id = _sample_id(database)
    repository.add_custody(
        sample_id=sample_id,
        actor="nour",
        action="relinquished",
        at="2026-03-14T07:10:00Z",
        counterparty="client driver",
    )
    repository.add_custody(
        sample_id=sample_id, actor="nour", action="received", at="2026-03-14T07:20:00Z"
    )
    assert custody_gaps(database, **WINDOW) == []


def test_a_release_without_a_receipt_is_named_as_such(database: Database) -> None:
    CustodyRepository(database).add_custody(
        sample_id=_sample_id(database), actor="nour", action="stored", at="2026-03-14T09:00:00Z"
    )
    database.execute("UPDATE samples SET status = 'released'")
    gaps = custody_gaps(database, **WINDOW)
    assert gaps[0]["problem"] == "no receipt recorded"


def test_the_chain_is_read_back_in_order(database: Database) -> None:
    repository = CustodyRepository(database)
    sample_id = _sample_id(database)
    for index, action in enumerate(("relinquished", "received", "stored", "retrieved")):
        repository.add_custody(
            sample_id=sample_id,
            actor="nour",
            action=action,
            at=f"2026-03-14T{8 + index:02d}:00:00Z",
        )
    events = repository.custody_for(sample_id)
    assert [event.action for event in events] == ["relinquished", "received", "stored", "retrieved"]
    assert custody_gaps(database, **WINDOW) == []


def test_a_window_that_ends_before_it_starts_is_refused(database: Database) -> None:
    with pytest.raises(InputError):
        custody_gaps(database, since="2027-01-01T00:00:00Z", until="2026-01-01T00:00:00Z")


def test_the_certificate_says_what_the_chain_shows(database: Database) -> None:
    """A client-facing document must not pretend the evidence is complete."""
    sample_id = _sample_id(database)
    assert custody_note(database, sample_id=sample_id) == "no custody entry"
    CustodyRepository(database).add_custody(
        sample_id=sample_id, actor="nour", action="stored", at="2026-03-14T09:00:00Z"
    )
    assert custody_note(database, sample_id=sample_id) == "no receipt recorded"
    CustodyRepository(database).add_custody(
        sample_id=sample_id, actor="nour", action="received", at="2026-03-14T09:30:00Z"
    )
    assert custody_note(database, sample_id=sample_id) == "received"
