"""What each account pays against the catalog, and how old that price is.

Three rules carry the report: only the list in force on the day counts, a line priced under the
catalog pulls the gap negative, and the age is counted from the day the list took effect.
"""

from __future__ import annotations

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.price_gap import price_gap

NOW = format_instant(START)
CLOCK = FixedClock(START)
AT = "2026-10-31"


def _list(database: Database, *, name: str, since: str, price: int, suffix: str) -> None:
    list_id = new_id("prl", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO price_lists (id, client_id, name, effective_from, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (list_id, CLIENT, name, since, NOW),
    )
    database.execute(
        """
        INSERT INTO price_list_items (id, price_list_id, method_analyte_id, price_cents)
        VALUES (?, ?, ?, ?)
        """,
        (f"pli-{suffix}", list_id, METHOD_ANALYTE, price),
    )


def test_a_negotiated_price_reads_against_the_catalog(database: Database) -> None:
    _list(database, name="2026", since="2026-01-05", price=2000, suffix="a")
    rows = price_gap(database, at=AT)
    assert [(row["catalog_cents"], row["negotiated_cents"], row["gap_bp"]) for row in rows] == [
        (2500, 2000, -2000)
    ]
    assert rows[0]["below_catalog"] == 1
    assert rows[0]["days_in_force"] == 299


def test_the_newest_list_in_force_wins(database: Database) -> None:
    _list(database, name="2026", since="2026-01-05", price=2000, suffix="b")
    _list(database, name="H2", since="2026-07-01", price=2600, suffix="c")
    rows = price_gap(database, at=AT)
    assert rows[0]["negotiated_cents"] == 2600
    assert rows[0]["gap_bp"] == 400


def test_a_list_that_starts_later_is_not_read(database: Database) -> None:
    _list(database, name="next", since="2026-12-01", price=1000, suffix="d")
    assert price_gap(database, at=AT) == []


def test_an_account_without_a_price_list_is_left_out(database: Database) -> None:
    assert price_gap(database, at=AT, client_code="NW-1") == []
