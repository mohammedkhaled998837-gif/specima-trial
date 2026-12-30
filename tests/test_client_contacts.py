"""Client contacts: the people to ring at an account, and who is first.

The rules worth testing are that the first contact added becomes primary, that a second primary
demotes the first rather than adding to it, that a repeated name is refused, and that removing the
primary leaves the account with no primary instead of promoting somebody nobody chose.
"""

from __future__ import annotations

import pytest

from specima.errors import DuplicateError, InputError
from specima.store.client_contacts import ClientContactRepository
from specima.store.clients import ClientRepository
from specima.store.db import Database


@pytest.fixture
def code(database: Database) -> str:
    ClientRepository(database).create(actor="nour", code="CT-1", name="Northwind Labs")
    return "CT-1"


def test_the_first_contact_becomes_the_one_to_ring_first(database: Database, code: str) -> None:
    contacts = ClientContactRepository(database)
    added = contacts.add(actor="nour", code=code, name="Hana", role="reception")
    assert added.primary is True
    assert added.role == "reception"


def test_a_second_primary_demotes_the_first(database: Database, code: str) -> None:
    contacts = ClientContactRepository(database)
    contacts.add(actor="nour", code=code, name="Hana")
    contacts.add(actor="nour", code=code, name="Omar", primary=True)
    listed = contacts.list_for(code)
    assert [(contact.name, contact.primary) for contact in listed] == [
        ("Omar", True),
        ("Hana", False),
    ]


def test_the_mark_moves_with_one_primary_left(database: Database, code: str) -> None:
    contacts = ClientContactRepository(database)
    contacts.add(actor="nour", code=code, name="Hana")
    contacts.add(actor="nour", code=code, name="Omar")
    promoted = contacts.make_primary(actor="nour", code=code, name="Omar")
    assert promoted.primary is True
    assert [contact.name for contact in contacts.list_for(code) if contact.primary] == ["Omar"]


def test_a_repeated_name_is_refused(database: Database, code: str) -> None:
    contacts = ClientContactRepository(database)
    contacts.add(actor="nour", code=code, name="Hana")
    with pytest.raises(DuplicateError):
        contacts.add(actor="nour", code=code, name="Hana")


def test_removing_the_primary_leaves_no_primary(database: Database, code: str) -> None:
    contacts = ClientContactRepository(database)
    contacts.add(actor="nour", code=code, name="Hana")
    contacts.add(actor="nour", code=code, name="Omar")
    contacts.remove(actor="nour", code=code, name="Hana")
    assert [(contact.name, contact.primary) for contact in contacts.list_for(code)] == [
        ("Omar", False)
    ]


def test_an_unknown_name_is_refused(database: Database, code: str) -> None:
    with pytest.raises(InputError):
        ClientContactRepository(database).remove(actor="nour", code=code, name="Nobody")
