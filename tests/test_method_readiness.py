"""What each method is missing before it can be run and billed."""

from __future__ import annotations

import pytest

from lab_setup import ANALYTE
from specima.store.db import Database
from specima.store.method_readiness import method_readiness


def test_a_guarded_method_shows_no_gaps(database: Database) -> None:
    rows = method_readiness(database)
    assert len(rows) == 1
    row = rows[0]
    assert row["method"] == "IC-NO3"
    assert row["analytes"] == 1
    assert row["guarded"] == 1
    assert row["unguarded"] == 0
    assert row["unpriced"] == 0


def test_a_method_with_no_instrument_and_no_control_opens_the_list(database: Database) -> None:
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, instrument_id, created_at)
        VALUES ('mth-bare', 'M-BARE', 'Bare method', 'spectrometry', NULL,
                '2026-03-01T08:00:00Z')
        """
    )
    database.execute(
        """
        INSERT INTO method_analytes (id, method_id, analyte_id, unit, detection_limit,
                                     reporting_limit, hold_hours, price_cents, created_at)
        VALUES ('ma-bare', 'mth-bare', ?, 'mg/L', '0.01', '0.05', 48, 0, '2026-03-01T08:00:00Z')
        """,
        (ANALYTE,),
    )
    rows = method_readiness(database)
    assert rows[0]["method"] == "M-BARE"
    assert rows[0]["instrument"] == "-"
    assert rows[0]["unguarded"] == 1
    assert rows[0]["unpriced"] == 1
    assert rows[0]["gaps"] == 3


@pytest.mark.parametrize("column", ["guarded", "unguarded", "unpriced", "gaps"])
def test_every_gap_column_is_a_count(database: Database, column: str) -> None:
    assert isinstance(method_readiness(database)[0][column], int)
