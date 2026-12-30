"""The identifier allowlist that keeps names out of SQL text."""

from __future__ import annotations

import pytest

from specima.errors import InputError
from specima.store.sqlident import NUMBERED_TABLES, REPORTABLE_TABLES, table_name


def test_an_allowed_name_comes_back() -> None:
    assert table_name("clients", allowed=REPORTABLE_TABLES) == "clients"
    assert table_name("invoices", allowed=NUMBERED_TABLES) == "invoices"


def test_an_unknown_name_is_refused() -> None:
    with pytest.raises(InputError) as caught:
        table_name("clients; DROP TABLE clients", allowed=REPORTABLE_TABLES)
    assert caught.value.context["table"] == "clients; DROP TABLE clients"
    assert "clients" in caught.value.context["allowed"]


def test_a_non_text_name_is_refused() -> None:
    with pytest.raises(InputError):
        table_name(5, allowed=REPORTABLE_TABLES)  # type: ignore[arg-type]
