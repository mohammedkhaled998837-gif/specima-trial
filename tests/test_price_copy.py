"""Copying one client's agreed prices onto another account.

The rules worth testing are the ones that cost money: the copy reads the source's list in force on
the day, the uplift is applied per line, and an account is never made to copy itself.
"""

from __future__ import annotations

import pytest

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, NotFoundError
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.prices import PriceRepository

NOW = format_instant(START)
CLOCK = FixedClock(START)


@pytest.fixture
def other(database: Database) -> str:
    client = ClientRepository(database).create(actor="nour", code="CP-2", name="Copied Ltd")
    return client.id


def _price(database: Database, *, client_id: str, since: str, cents: int) -> None:
    PriceRepository(database).set_price(
        actor="nour",
        client_id=client_id,
        list_name="2026",
        effective_from=since,
        effective_to=None,
        method_analyte_id=METHOD_ANALYTE,
        price_cents=cents,
    )


def test_the_copy_lands_on_the_other_account(database: Database, other: str) -> None:
    _price(database, client_id=CLIENT, since="2026-01-05", cents=2000)
    copied = PriceRepository(database).copy_prices(
        actor="nour",
        from_client_id=CLIENT,
        to_client_id=other,
        list_name="group rates",
        effective_from="2026-10-01",
        effective_to=None,
    )
    assert [(entry.client_code, entry.price_cents) for entry in copied] == [("CP-2", 2000)]
    assert len(PriceRepository(database).prices(client_id=other)) == 1


def test_the_uplift_is_applied_per_line(database: Database, other: str) -> None:
    _price(database, client_id=CLIENT, since="2026-01-05", cents=2000)
    copied = PriceRepository(database).copy_prices(
        actor="nour",
        from_client_id=CLIENT,
        to_client_id=other,
        list_name="group rates",
        effective_from="2026-10-01",
        effective_to=None,
        uplift_bp=500,
    )
    assert copied[0].price_cents == 2100


def test_a_client_cannot_copy_its_own_prices(database: Database) -> None:
    _price(database, client_id=CLIENT, since="2026-01-05", cents=2000)
    with pytest.raises(InputError):
        PriceRepository(database).copy_prices(
            actor="nour",
            from_client_id=CLIENT,
            to_client_id=CLIENT,
            list_name="again",
            effective_from="2026-10-01",
            effective_to=None,
        )


def test_an_account_with_no_prices_has_nothing_to_copy(database: Database, other: str) -> None:
    with pytest.raises(NotFoundError):
        PriceRepository(database).copy_prices(
            actor="nour",
            from_client_id=CLIENT,
            to_client_id=other,
            list_name="group rates",
            effective_from="2026-10-01",
            effective_to=None,
        )


def test_a_later_list_is_not_copied_into_an_earlier_one(database: Database, other: str) -> None:
    _price(database, client_id=CLIENT, since="2026-01-05", cents=2000)
    _price(database, client_id=CLIENT, since="2026-12-01", cents=9000)
    copied = PriceRepository(database).copy_prices(
        actor="nour",
        from_client_id=CLIENT,
        to_client_id=other,
        list_name="group rates",
        effective_from="2026-10-01",
        effective_to=None,
    )
    assert copied[0].price_cents == 2000


def test_the_same_new_list_twice_updates_instead_of_duplicating(
    database: Database, other: str
) -> None:
    _price(database, client_id=CLIENT, since="2026-01-05", cents=2000)
    repository = PriceRepository(database)
    for _ in range(2):
        repository.copy_prices(
            actor="nour",
            from_client_id=CLIENT,
            to_client_id=other,
            list_name="group rates",
            effective_from="2026-10-01",
            effective_to=None,
        )
    assert len(repository.prices(client_id=other)) == 1
