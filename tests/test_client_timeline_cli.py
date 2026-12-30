"""`client timeline` from the command line: the events, the file and the unknown code."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.store.db import Database

NOW = format_instant(START)
CODE = "NW-1"


@pytest.fixture
def db_path(database: Database) -> str:
    database.execute(
        """
        INSERT INTO invoices (id, number, client_id, period_start, period_end, status, issue_date,
                              due_date, net_cents, tax_rate_bp, tax_cents, total_cents,
                              paid_cents, created_at, updated_at)
        VALUES ('inv-ctlc-1', 'INV-CTLC-1', ?, '2026-03-01', '2026-03-31', 'paid', '2026-03-20',
                '2026-04-19', 5000, 1400, 700, 5700, 5700, ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO payments (id, reference, client_id, received_on, amount_cents, method, status,
                             created_at)
        VALUES ('pay-ctlc-1', 'R-CTLC-1', ?, '2026-03-25', 5700, 'card', 'allocated', ?)
        """,
        (CLIENT, NOW),
    )
    return str(database.path)


def test_the_report_prints_the_events_in_order(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "client", "timeline", CODE])
    assert result.exit_code == 0, result.output
    assert "INV-CTLC-1" in result.output
    assert "R-CTLC-1" in result.output
    assert result.output.index("INV-CTLC-1") < result.output.index("R-CTLC-1")


def test_the_report_writes_the_events_to_a_file(db_path: str, tmp_path: Path) -> None:
    target = tmp_path / "account.csv"
    result = CliRunner().invoke(
        main, ["--db", db_path, "client", "timeline", CODE, "--out", str(target)]
    )
    assert result.exit_code == 0, result.output
    assert target.read_text().splitlines()[0].startswith("at,kind,what")


def test_an_unknown_account_is_refused(db_path: str) -> None:
    result = CliRunner().invoke(main, ["--db", db_path, "client", "timeline", "NOPE"])
    assert result.exit_code == 2
    assert "no such client" in result.output
