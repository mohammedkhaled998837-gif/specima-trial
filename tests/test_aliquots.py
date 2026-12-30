"""Splitting a sample into aliquots, and the states that refuse it."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import InputError, NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.aliquots import aliquot_by_label, aliquots_for, split_sample
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.testing import TestRepository

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)


@pytest.fixture
def database(tmp_path: Path) -> Database:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    now = format_instant(START)
    client_id = new_id("clt", clock=CLOCK)
    handle.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (client_id, now, now),
    )
    handle.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'received', ?, ?)
        """,
        (new_id("smp", clock=CLOCK), client_id, now, now),
    )
    return handle


def test_a_sample_splits_into_labelled_parts(database: Database) -> None:
    created = split_sample(database, actor="nour", sample_code="NW-0001", parts=3, volume_ml="250")
    assert [item.label for item in created] == ["A", "B", "C"]
    assert all(item.volume_ml == "250" for item in created)
    assert [item.label for item in aliquots_for(database, created[0].sample_id)] == [
        "A",
        "B",
        "C",
    ]


def test_the_split_is_audited(database: Database) -> None:
    split_sample(database, actor="nour", sample_code="NW-0001", parts=2)
    entries = database.query_all(
        "SELECT action, actor FROM audit_entries WHERE action = 'sample.split'"
    )
    assert entries
    assert entries[0]["actor"] == "nour"


def test_the_same_labels_cannot_be_created_twice(database: Database) -> None:
    split_sample(database, actor="nour", sample_code="NW-0001", parts=2)
    with pytest.raises(RuleViolation):
        split_sample(database, actor="nour", sample_code="NW-0001", parts=1)


def test_a_rejected_sample_cannot_be_split(database: Database) -> None:
    database.execute("UPDATE samples SET status = 'rejected' WHERE code = 'NW-0001'")
    with pytest.raises(RuleViolation):
        split_sample(database, actor="nour", sample_code="NW-0001", parts=2)


def test_the_part_count_is_bounded(database: Database) -> None:
    with pytest.raises(InputError):
        split_sample(database, actor="nour", sample_code="NW-0001", parts=0)
    with pytest.raises(InputError):
        split_sample(database, actor="nour", sample_code="NW-0001", parts=21)


def test_an_unknown_sample_is_unusable(database: Database) -> None:
    with pytest.raises(InputError):
        split_sample(database, actor="nour", sample_code="NW-9", parts=2)


def test_an_aliquot_is_found_by_the_label_on_its_tube(database: Database) -> None:
    split_sample(database, actor="nour", sample_code="NW-0001", parts=2)
    found = aliquot_by_label(database, "NW-0001", "b")
    assert found.label == "B"


def test_a_test_records_the_aliquot_it_uses(database: Database) -> None:
    split_sample(database, actor="nour", sample_code="NW-0001", parts=2)
    sample_id = aliquot_by_label(database, "NW-0001", "A").sample_id
    method_analyte_id = _seed_method_analyte(database)
    ordered = TestRepository(database).order_test(
        actor="nour",
        sample_id=sample_id,
        method_analyte_id=method_analyte_id,
        aliquot_label="b",
    )
    row = database.query_one("SELECT aliquot_id FROM sample_tests WHERE id = ?", (ordered.id,))
    assert row is not None
    assert row["aliquot_id"] == aliquot_by_label(database, "NW-0001", "B").id


def test_an_unknown_aliquot_label_is_not_found(database: Database) -> None:
    split_sample(database, actor="nour", sample_code="NW-0001", parts=1)
    method_analyte_id = _seed_method_analyte(database)
    row = database.query_one("SELECT id FROM samples WHERE code = 'NW-0001'")
    assert row is not None
    with pytest.raises(NotFoundError):
        TestRepository(database).order_test(
            actor="nour",
            sample_id=row["id"],
            method_analyte_id=method_analyte_id,
            aliquot_label="Z",
        )


def _seed_method_analyte(database: Database) -> str:
    now = format_instant(START)
    analyte_id, method_id, method_analyte_id = (
        new_id("ana", clock=CLOCK),
        new_id("mth", clock=CLOCK),
        new_id("mta", clock=CLOCK),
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
    return method_analyte_id
