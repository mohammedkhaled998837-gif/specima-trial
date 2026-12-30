"""The catalog refuses what would make a price or a limit meaningless.

A method-analyte carries the unit, the detection limit, the reporting limit and the
price of one measurement. Every refusal below protects one of those: a pair that does
not exist, a pair declared twice, a reporting limit under the detection limit, and a
code the laboratory already uses.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.clock import FixedClock
from specima.errors import DuplicateError, InputError, NotFoundError
from specima.store.catalog import CatalogRepository
from specima.store.db import Database
from specima.store.migrations import apply_migrations

CLOCK = FixedClock(datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc))


@pytest.fixture
def catalog(tmp_path: Path) -> Iterator[CatalogRepository]:
    database = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(database)
    repository = CatalogRepository(database)
    repository.add_analyte(actor="nour", code="NO3", name="Nitrate", unit="mg/L")
    repository.add_method(actor="nour", code="IC", name="Ion chromatography", technique="IC")
    repository.add_method_analyte(
        actor="nour",
        method_code="IC",
        analyte_code="NO3",
        unit="mg/L",
        detection_limit="0.5",
        reporting_limit="0.5",
        hold_hours=48,
        price_cents=2500,
    )
    yield repository
    database.close()


def test_a_pair_that_is_declared_twice_is_refused(catalog: CatalogRepository) -> None:
    with pytest.raises(DuplicateError):
        catalog.add_method_analyte(
            actor="nour",
            method_code="IC",
            analyte_code="NO3",
            unit="mg/L",
            detection_limit="0.5",
            reporting_limit="0.5",
            hold_hours=48,
            price_cents=2500,
        )


def test_a_pair_needs_a_method_that_exists(catalog: CatalogRepository) -> None:
    with pytest.raises(NotFoundError):
        catalog.add_method_analyte(
            actor="nour",
            method_code="HPLC",
            analyte_code="NO3",
            unit="mg/L",
            detection_limit="0.5",
            reporting_limit="0.5",
            hold_hours=48,
            price_cents=2500,
        )


def test_a_reporting_limit_below_the_detection_limit_is_refused(
    catalog: CatalogRepository,
) -> None:
    catalog.add_analyte(actor="nour", code="P04", name="Phosphate", unit="mg/L")
    with pytest.raises(InputError, match="reporting limit"):
        catalog.add_method_analyte(
            actor="nour",
            method_code="IC",
            analyte_code="P04",
            unit="mg/L",
            detection_limit="1.0",
            reporting_limit="0.2",
            hold_hours=48,
            price_cents=2500,
        )


def test_an_analyte_code_is_used_once(catalog: CatalogRepository) -> None:
    with pytest.raises(DuplicateError):
        catalog.add_analyte(actor="nour", code="NO3", name="Nitrate again", unit="mg/L")
