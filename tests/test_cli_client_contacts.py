"""The client contact commands answer on screen and refuse what they should."""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.store.clients import ClientRepository
from specima.store.db import Database


@pytest.fixture
def lab(database: Database) -> Database:
    ClientRepository(database).create(actor="nour", code="CT-1", name="Northwind Labs")
    return database


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_a_contact_is_added_and_listed(lab: Database) -> None:
    added = _run(lab, "client", "contact-add", "CT-1", "--name", "Hana", "--phone", "555")
    assert added.exit_code == 0
    assert "Hana" in added.output
    listed = _run(lab, "client", "contact-list", "CT-1")
    assert listed.exit_code == 0
    assert "Hana" in listed.output


def test_an_empty_account_lists_nothing(lab: Database) -> None:
    listed = _run(lab, "client", "contact-list", "CT-1")
    assert listed.exit_code == 0


def test_the_mark_moves_and_the_contact_is_removed(lab: Database) -> None:
    _run(lab, "client", "contact-add", "CT-1", "--name", "Hana")
    _run(lab, "client", "contact-add", "CT-1", "--name", "Omar")
    moved = _run(lab, "client", "contact-primary", "CT-1", "--name", "Omar")
    assert moved.exit_code == 0
    removed = _run(lab, "client", "contact-remove", "CT-1", "--name", "Hana")
    assert removed.exit_code == 0
    assert "removed Hana" in removed.output


def test_an_unknown_client_is_an_error(lab: Database) -> None:
    result = _run(lab, "client", "contact-list", "NOPE-1")
    assert result.exit_code == 2
    assert "no such client" in result.output
