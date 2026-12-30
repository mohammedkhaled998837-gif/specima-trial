"""A window that ends before it starts is a typo, not a report with nothing in it."""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.errors import InputError
from specima.store.db import Database
from specima.store.reports import window_scope


def test_a_reversed_window_is_refused(database: Database) -> None:
    with pytest.raises(InputError) as refused:
        window_scope(database, since="2026-03-31", until="2026-03-01", client_code=None)
    assert "2026-03-31" in str(refused.value)


def test_a_forward_window_is_read_as_its_days(database: Database) -> None:
    start, end, client_id = window_scope(
        database, since="2026-03-01T08:00:00Z", until="2026-03-31T09:00:00Z", client_code=None
    )
    assert (start, end, client_id) == ("2026-03-01", "2026-03-31", None)


@pytest.mark.parametrize(
    "command",
    [
        ["report", "site-revenue"],
        ["report", "instrument-revenue"],
        ["report", "hold-value"],
    ],
)
def test_a_report_refuses_the_window_instead_of_printing_an_empty_table(
    database: Database, command: list[str]
) -> None:
    result = CliRunner().invoke(
        main, ["--db", str(database.path), *command, "--from", "2026-03-31", "--to", "2026-03-01"]
    )
    assert result.exit_code == 2, result.output
    assert "on or after" in result.output
