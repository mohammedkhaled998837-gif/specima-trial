"""The permit limits in force, and how much work has been judged against each one."""

from __future__ import annotations

import pytest

from lab_setup import ANALYTE, CLIENT, METHOD_ANALYTE, START
from specima.clock import format_instant
from specima.errors import NotFoundError
from specima.store.db import Database
from specima.store.permit_limits import permit_limits

NOW = format_instant(START)


@pytest.fixture
def site(database: Database) -> Database:
    database.execute(
        """
        INSERT INTO sites (id, code, client_id, name, matrix, created_at)
        VALUES ('sit-pl-1', 'SITE-PL', ?, 'Borehole 7', 'groundwater', ?)
        """,
        (CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO permit_limits (id, site_id, analyte_id, comparison, upper_value, unit,
                                   effective_from, created_at)
        VALUES ('pl-pl-1', 'sit-pl-1', ?, 'max', '50', 'mg/l', '2026-01-01', ?)
        """,
        (ANALYTE, NOW),
    )
    database.execute(
        """
        INSERT INTO permit_limits (id, site_id, analyte_id, comparison, lower_value, upper_value,
                                   unit, effective_from, created_at)
        VALUES ('pl-pl-2', 'sit-pl-1', ?, 'range', '6.5', '8.5', 'ph', '2026-02-01', ?)
        """,
        (ANALYTE, NOW),
    )
    return database


def test_the_limits_in_force_are_listed(site: Database) -> None:
    rows = permit_limits(site, at="2026-03-14")
    assert len(rows) == 2
    assert rows[0]["site"] == "SITE-PL"
    assert rows[0]["limit"] == "<= 50 mg/l"
    assert rows[1]["limit"] == "6.5 to 8.5 ph"
    assert rows[0]["effective_to"] == "open"


def test_a_limit_that_stopped_before_the_day_is_not_in_force(site: Database) -> None:
    site.execute("UPDATE permit_limits SET effective_to = '2026-02-28' WHERE id = 'pl-pl-1'")
    rows = permit_limits(site, at="2026-03-14")
    assert [row["limit"] for row in rows] == ["6.5 to 8.5 ph"]


def test_the_results_judged_under_a_limit_are_counted(site: Database) -> None:
    site.execute(
        """
        INSERT INTO samples (id, code, client_id, site_id, matrix, collected_at, status, created_at,
                             updated_at)
        VALUES ('smp-pl-1', 'S-PL1', ?, 'sit-pl-1', 'groundwater', '2026-03-14T07:00:00Z',
                'released', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    site.execute(
        """
        INSERT INTO sample_tests (id, sample_id, method_analyte_id, status, ordered_at, due_at,
                                  price_cents, rush)
        VALUES ('tst-pl-1', 'smp-pl-1', ?, 'released', '2026-03-14T08:00:00Z',
                '2026-03-17T08:00:00Z', 3300, 0)
        """,
        (METHOD_ANALYTE,),
    )
    site.execute(
        """
        INSERT INTO results (id, sample_test_id, value, qualifier, dilution_factor, entered_at,
                             entered_by, status)
        VALUES ('res-pl-1', 'tst-pl-1', '12', 'none', 1, '2026-03-15T09:00:00Z', 'hala',
                'released')
        """
    )
    rows = permit_limits(site, at="2026-03-14")
    assert [row["judged"] for row in rows] == [1, 1]


def test_one_site_can_be_read_on_its_own(site: Database) -> None:
    rows = permit_limits(site, at="2026-03-14", site_code="site-pl")
    assert len(rows) == 2
    with pytest.raises(NotFoundError):
        permit_limits(site, at="2026-03-14", site_code="NOPE")
