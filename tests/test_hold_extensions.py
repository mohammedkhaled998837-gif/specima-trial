"""Hold-time extensions: the request, the decision, and the moved due date."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, add_hours, format_instant, parse_instant
from specima.errors import InputError, NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.db import Database
from specima.store.hold_extensions import (
    decide_extension,
    extensions_for,
    get_extension,
    request_extension,
)
from specima.store.migrations import apply_migrations
from specima.store.testing import TestRepository

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
COLLECTED = "2026-03-14T07:00:00Z"


@pytest.fixture
def database(tmp_path: Path) -> Database:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    _seed(handle)
    return handle


def _seed(database: Database) -> None:
    now = format_instant(START)
    client_id, analyte_id, method_id = (
        new_id("clt", clock=CLOCK),
        new_id("ana", clock=CLOCK),
        new_id("mth", clock=CLOCK),
    )
    method_analyte_id = new_id("mta", clock=CLOCK)
    database.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (client_id, now, now),
    )
    database.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (analyte_id, now),
    )
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, created_at)
        VALUES (?, 'IC-NO3', 'IC nitrate', 'IC', ?)
        """,
        (method_id, now),
    )
    database.execute(
        """
        INSERT INTO method_analytes (
            id, method_id, analyte_id, unit, detection_limit, reporting_limit,
            hold_hours, price_cents, created_at
        ) VALUES (?, ?, ?, 'mg/L', '0.5', '0.5', 48, 2500, ?)
        """,
        (method_analyte_id, method_id, analyte_id, now),
    )
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', ?, 'received', ?, ?)
        """,
        (new_id("smp", clock=CLOCK), client_id, COLLECTED, now, now),
    )
    row = database.query_one("SELECT id FROM samples WHERE code = 'NW-0001'")
    assert row is not None
    sample_id = row["id"]
    TestRepository(database).order_test(
        actor="nour",
        sample_id=sample_id,
        method_analyte_id=method_analyte_id,
    )


def _test_id(database: Database) -> str:
    row = database.query_one("SELECT id FROM sample_tests")
    assert row is not None
    return str(row["id"])


def test_a_request_is_recorded_with_its_reason(database: Database) -> None:
    extension = request_extension(
        database, actor="hala", test_id=_test_id(database), hours=24, reason="instrument down"
    )
    assert extension.status == "requested"
    assert extension.requested_hours == 24
    assert extension.requested_by == "hala"
    assert get_extension(database, extension.id).reason == "instrument down"


def test_a_grant_moves_the_due_date(database: Database) -> None:
    test_id = _test_id(database)
    before = TestRepository(database).get_test(test_id).due_at
    extension = request_extension(
        database, actor="hala", test_id=test_id, hours=24, reason="instrument down"
    )
    decide_extension(database, actor="nour", extension_id=extension.id, approve=True, note="ok")
    after = TestRepository(database).get_test(test_id).due_at
    assert after > before
    assert get_extension(database, extension.id).status == "approved"


def test_a_refusal_leaves_the_due_date_alone(database: Database) -> None:
    test_id = _test_id(database)
    before = TestRepository(database).get_test(test_id).due_at
    extension = request_extension(
        database, actor="hala", test_id=test_id, hours=24, reason="instrument down"
    )
    decide_extension(
        database, actor="nour", extension_id=extension.id, approve=False, note="too late"
    )
    assert TestRepository(database).get_test(test_id).due_at == before
    assert get_extension(database, extension.id).status == "refused"


def test_a_request_is_decided_once(database: Database) -> None:
    extension = request_extension(
        database, actor="hala", test_id=_test_id(database), hours=12, reason="instrument down"
    )
    decide_extension(database, actor="nour", extension_id=extension.id, approve=True)
    with pytest.raises(RuleViolation):
        decide_extension(database, actor="nour", extension_id=extension.id, approve=False)


def test_one_open_request_at_a_time(database: Database) -> None:
    test_id = _test_id(database)
    request_extension(database, actor="hala", test_id=test_id, hours=12, reason="first")
    with pytest.raises(RuleViolation):
        request_extension(database, actor="hala", test_id=test_id, hours=12, reason="second")


def test_the_hours_are_bounded(database: Database) -> None:
    test_id = _test_id(database)
    with pytest.raises(InputError):
        request_extension(database, actor="hala", test_id=test_id, hours=0, reason="zero")
    with pytest.raises(InputError):
        request_extension(database, actor="hala", test_id=test_id, hours=721, reason="forever")


def test_a_released_test_cannot_be_extended(database: Database) -> None:
    test_id = _test_id(database)
    database.execute("UPDATE sample_tests SET status = 'released' WHERE id = ?", (test_id,))
    with pytest.raises(RuleViolation):
        request_extension(database, actor="hala", test_id=test_id, hours=12, reason="late")


def test_an_unknown_extension_is_not_found(database: Database) -> None:
    with pytest.raises(NotFoundError):
        get_extension(database, new_id("hex", clock=CLOCK))


def test_the_requests_are_listed_for_the_test(database: Database) -> None:
    test_id = _test_id(database)
    extension = request_extension(database, actor="hala", test_id=test_id, hours=6, reason="a")
    decide_extension(database, actor="nour", extension_id=extension.id, approve=False)
    second = request_extension(database, actor="hala", test_id=test_id, hours=8, reason="b")
    assert [item.id for item in extensions_for(database, test_id)] == [extension.id, second.id]


def test_a_grant_moves_the_due_date_by_exactly_the_hours_asked_for(database: Database) -> None:
    test_id = _test_id(database)
    before = TestRepository(database).get_test(test_id).due_at
    extension = request_extension(
        database, actor="hala", test_id=test_id, hours=24, reason="instrument down"
    )
    decide_extension(database, actor="nour", extension_id=extension.id, approve=True)
    after = TestRepository(database).get_test(test_id).due_at
    moved = add_hours(parse_instant(before), 24)
    assert after == format_instant(moved)
    assert parse_instant(after) - parse_instant(before) == timedelta(hours=24)
