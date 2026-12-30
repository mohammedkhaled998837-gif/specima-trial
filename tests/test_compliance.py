"""Site registration, permit limits and the verdicts they produce."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock, format_instant
from specima.errors import DuplicateError, InputError, NotFoundError, RuleViolation
from specima.ids import new_id
from specima.store.compliance import evaluate_sample
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.samples import SampleRepository
from specima.store.sites import add_permit_limit, add_site, list_sites, site_by_id, site_limits

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
COUNTER = iter(range(1, 200))


def _id(prefix: str) -> str:
    value = next(COUNTER)
    return new_id(prefix, clock=CLOCK, random_source=lambda n: bytes([value]) * n)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    handle.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (CLIENT, format_instant(START), format_instant(START)),
    )
    handle.execute(
        """
        INSERT INTO analytes (id, code, name, default_unit, created_at)
        VALUES (?, 'NO3', 'Nitrate', 'mg/L', ?)
        """,
        (ANALYTE, format_instant(START)),
    )
    yield handle
    handle.close()


CLIENT = _id("clt")
ANALYTE = _id("ana")


def test_a_site_is_registered_once_per_client(database: Database) -> None:
    site_id = add_site(
        database,
        actor="nour",
        client_id=CLIENT,
        code="s-1",
        name="Borehole 1",
        matrix="groundwater",
    )
    assert site_id.startswith("sit_")
    with pytest.raises(DuplicateError):
        add_site(database, actor="nour", client_id=CLIENT, code="S-1", name="Again", matrix="soil")


def test_a_site_needs_a_known_matrix_and_client(database: Database) -> None:
    with pytest.raises(InputError):
        add_site(database, actor="nour", client_id=CLIENT, code="S-1", name="X", matrix="lava")
    with pytest.raises(NotFoundError):
        add_site(database, actor="nour", client_id=_id("clt"), code="S-1", name="X", matrix="soil")


def test_a_permit_limit_needs_the_bounds_its_comparison_requires(database: Database) -> None:
    site_id = add_site(
        database, actor="nour", client_id=CLIENT, code="S-1", name="Borehole 1", matrix="soil"
    )
    with pytest.raises(InputError):
        add_permit_limit(
            database,
            actor="nour",
            site_id=site_id,
            analyte_code="NO3",
            comparison="max",
            unit="mg/L",
            effective_from="2026-01-01",
        )
    with pytest.raises(InputError):
        add_permit_limit(
            database,
            actor="nour",
            site_id=site_id,
            analyte_code="NO3",
            comparison="floor",
            unit="mg/L",
            effective_from="2026-01-01",
            upper="1",
        )
    with pytest.raises(NotFoundError):
        add_permit_limit(
            database,
            actor="nour",
            site_id=site_id,
            analyte_code="XX",
            comparison="max",
            unit="mg/L",
            effective_from="2026-01-01",
            upper="1",
        )
    limit_id = add_permit_limit(
        database,
        actor="nour",
        site_id=site_id,
        analyte_code="NO3",
        comparison="range",
        unit="mg/L",
        effective_from="2026-01-01",
        lower="1",
        upper="10",
    )
    assert limit_id.startswith("prm_")


def test_a_sample_without_a_site_has_nothing_to_assess(database: Database) -> None:
    sample_id = _id("smp")
    now = format_instant(START)
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, status, created_at, updated_at
        ) VALUES (?, 'NW-0001', ?, 'groundwater', '2026-03-14T07:00:00Z', 'released', ?, ?)
        """,
        (sample_id, CLIENT, now, now),
    )
    method_id, method_analyte_id = _id("mth"), _id("mta")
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
        (method_analyte_id, method_id, ANALYTE, now),
    )
    test_id = _id("tst")
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'released', '2026-03-14T07:00:00Z', '2026-03-15T07:00:00Z', 2500, 0)
        """,
        (test_id, sample_id, method_analyte_id),
    )
    database.execute(
        """
        INSERT INTO results (
            id, sample_test_id, value, qualifier, dilution_factor, entered_at,
            entered_by, status, verified_at, verified_by
        ) VALUES (?, ?, '0.5', 'non_detect', 1, ?, 'hala', 'released', ?, 'nour')
        """,
        (_id("res"), test_id, now, now),
    )
    verdicts = evaluate_sample(database, sample_id)
    assert [verdict.verdict for verdict in verdicts] == ["not_assessed"]
    assert verdicts[0].is_failure is False

    # Attach the sample to a site with a band: a non-detect proves nothing about a floor.
    site_id = add_site(
        database,
        actor="nour",
        client_id=CLIENT,
        code="S-9",
        name="Borehole 9",
        matrix="groundwater",
    )
    database.execute("UPDATE samples SET site_id = ? WHERE id = ?", (site_id, sample_id))
    add_permit_limit(
        database,
        actor="nour",
        site_id=site_id,
        analyte_code="NO3",
        comparison="range",
        unit="mg/L",
        effective_from="2026-01-01",
        lower="1",
        upper="10",
    )
    assessed = evaluate_sample(database, sample_id)
    assert [verdict.verdict for verdict in assessed] == ["indeterminate"]
    assert assessed[0].limit_text == "1..10 mg/L"
    assert assessed[0].as_dict()["comparison"] == "range"


def test_a_site_cannot_be_attached_to_another_clients_sample(database: Database) -> None:
    """The site decides which permit limits apply, so it cannot be another client's.

    `assign_site` refuses a site whose client is not the sample's client: attaching it
    would judge one client's water against another client's permit.
    """
    other = _id("clt")
    database.execute(
        "INSERT INTO clients (id, code, name, created_at, updated_at)"
        " VALUES (?, 'NW-2', 'Other', ?, ?)",
        (other, format_instant(START), format_instant(START)),
    )
    add_site(
        database,
        actor="nour",
        client_id=other,
        code="S-9",
        name="Their outfall",
        matrix="surface_water",
    )
    sample = SampleRepository(database).register(
        actor="nour",
        client_id=CLIENT,
        code="NW-0001",
        matrix="surface_water",
        collected_at="2026-03-14T06:00:00Z",
    )
    with pytest.raises(RuleViolation, match="belongs to another client"):
        SampleRepository(database).assign_site(actor="nour", sample_id=sample.id, site_code="S-9")


def test_the_sites_of_one_client_can_be_listed(database: Database) -> None:
    """A site with a matrix and no limits is a site whose results cannot be judged."""
    first = add_site(
        database, actor="nour", client_id=CLIENT, code="S-1", name="Well 1", matrix="groundwater"
    )
    add_site(
        database, actor="nour", client_id=CLIENT, code="S-2", name="Intake", matrix="drinking_water"
    )
    listed = list_sites(database)
    assert [row["code"] for row in listed] == ["S-1", "S-2"]
    assert {row["matrix"] for row in listed} == {"groundwater", "drinking_water"}
    assert all(row["limits"] == 0 for row in listed)
    add_permit_limit(
        database,
        actor="nour",
        site_id=first,
        analyte_code="NO3",
        comparison="max",
        unit="mg/L",
        effective_from="2026-01-01",
        upper="50",
    )
    mine = list_sites(database, client_id=CLIENT)
    assert len(mine) == 2
    assert [row["limits"] for row in mine] == [1, 0]
    assert list_sites(database, client_id=_id("clt")) == []


def test_one_site_carries_its_limits_and_its_client(database: Database) -> None:
    site_id = add_site(
        database, actor="nour", client_id=CLIENT, code="S-1", name="Well 1", matrix="groundwater"
    )
    add_permit_limit(
        database,
        actor="nour",
        site_id=site_id,
        analyte_code="NO3",
        comparison="max",
        unit="mg/L",
        effective_from="2026-01-01",
        upper="50",
    )
    found = site_by_id(database, site_id=site_id)
    assert found["code"] == "S-1"
    assert found["client"]
    assert found["matrix"] == "groundwater"
    limits = site_limits(database, site_id=site_id)
    assert len(limits) == 1
    assert limits[0]["analyte"] == "NO3"
    assert limits[0]["comparison"] == "max"
    assert limits[0]["upper_value"] == "50"
    assert limits[0]["effective_to"] is None


def test_an_unknown_site_is_a_not_found_error(database: Database) -> None:
    with pytest.raises(NotFoundError):
        site_by_id(database, site_id=_id("sit"))
