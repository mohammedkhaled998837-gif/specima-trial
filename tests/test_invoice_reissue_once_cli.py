"""`invoice reissue` twice on one voided invoice: the command refuses it as the service does."""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from lab_setup import CLIENT, START
from specima.cli.main import main
from specima.clock import format_instant
from specima.ids import new_id
from specima.store.db import Database

NOW = format_instant(START)


@pytest.fixture
def voided(database: Database) -> str:
    invoice_id = new_id("inv", clock=database.clock, random_source=lambda _: b"q" * 10)
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, 'INV-CLI-ONCE', ?, '2026-09-01', '2026-09-30', 'void', '2026-10-01',
                  '2026-10-31', 3000, 0, 0, 3000, 0, ?, ?)
        """,
        (invoice_id, CLIENT, NOW, NOW),
    )
    database.execute(
        """
        INSERT INTO invoice_lines (
            id, invoice_id, position, kind, description, quantity, unit_price_cents, amount_cents
        ) VALUES ('inl-cli-once', ?, 1, 'test', 'Nitrate', 1, 3000, 3000)
        """,
        (invoice_id,),
    )
    return invoice_id


def test_the_second_reissue_stops_with_the_negative_status(database: Database, voided: str) -> None:
    runner = CliRunner()
    first = runner.invoke(
        main, ["--db", str(database.path), "invoice", "reissue", voided, "--on", "2026-03-10"]
    )
    assert first.exit_code == 0, first.output
    second = runner.invoke(
        main, ["--db", str(database.path), "invoice", "reissue", voided, "--on", "2026-03-11"]
    )
    assert second.exit_code == 1
    assert "already been reissued" in second.output
    assert "INV-CLI-ONCE" in second.output
