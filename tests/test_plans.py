"""A payment plan is the arrangement the office agreed instead of chasing.

The tests that matter are the division - a plan has to add up to exactly the balance it
divided, with the remainder on the last installment - the refusals, and that the chase
leaves a planned invoice alone while the chase list still shows it.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.errors import InputError, RuleViolation
from specima.ids import new_id
from specima.store.db import Database
from specima.store.migrations import apply_migrations
from specima.store.plan_reports import (
    late_installments,
    plan_book,
    plan_history,
    plan_schedule_by_client,
    plans_at,
)
from specima.store.plans import (
    agree_plan,
    change_plan,
    plan_for,
    record_installment,
    release_plan,
)
from specima.store.reminders import chase_list, record_reminder

START = datetime(2026, 5, 20, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)
CLIENT = new_id("clt", clock=CLOCK, random_source=lambda n: b"\x01" * n)
NOW = format_instant(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    handle.execute(
        """
        INSERT INTO clients (id, code, name, created_at, updated_at)
        VALUES (?, 'NW-1', 'Northline', ?, ?)
        """,
        (CLIENT, NOW, NOW),
    )
    yield handle
    handle.close()


def _invoice(
    database: Database, *, suffix: str = "A", total_cents: int = 10_000, paid_cents: int = 0
) -> str:
    ident = new_id("inv", clock=CLOCK, random_source=lambda _: (suffix.encode() * 10)[:10])
    database.execute(
        """
        INSERT INTO invoices (
            id, number, client_id, period_start, period_end, status, issue_date, due_date,
            net_cents, tax_rate_bp, tax_cents, total_cents, paid_cents, created_at, updated_at
        ) VALUES (?, ?, ?, '2026-04-01', '2026-04-30', 'issued', '2026-04-01', '2026-05-01',
                  ?, 0, 0, ?, ?, ?, ?)
        """,
        (ident, f"INV-{suffix}", CLIENT, total_cents, total_cents, paid_cents, NOW, NOW),
    )
    return ident


def test_the_schedule_adds_up_to_the_balance_it_divided(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=10_000)
    plan = agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    assert [row["amount_cents"] for row in plan["schedule"]] == [3333, 3333, 3334]
    assert sum(row["amount_cents"] for row in plan["schedule"]) == 10_000
    assert [row["due_on"] for row in plan["schedule"]] == [
        "2026-06-01",
        "2026-07-01",
        "2026-07-31",
    ]


def test_a_plan_divides_what_is_still_owed_not_what_was_billed(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=10_000, paid_cents=4_000)
    plan = agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    assert plan["amount_cents"] == 6_000
    assert [row["amount_cents"] for row in plan["schedule"]] == [3_000, 3_000]


def test_a_settled_invoice_cannot_be_planned(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=5_000, paid_cents=5_000)
    with pytest.raises(RuleViolation, match="owes nothing"):
        agree_plan(
            database,
            actor="nour",
            invoice_id=invoice_id,
            agreed_on="2026-05-20",
            first_on="2026-06-01",
            installments=2,
        )


def test_a_schedule_cannot_start_before_it_was_agreed(database: Database) -> None:
    invoice_id = _invoice(database)
    with pytest.raises(RuleViolation, match="first installment"):
        agree_plan(
            database,
            actor="nour",
            invoice_id=invoice_id,
            agreed_on="2026-05-20",
            first_on="2026-05-01",
            installments=2,
        )


def test_one_plan_per_invoice(database: Database) -> None:
    invoice_id = _invoice(database)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    with pytest.raises(RuleViolation, match="already on a plan"):
        agree_plan(
            database,
            actor="nour",
            invoice_id=invoice_id,
            agreed_on="2026-05-20",
            first_on="2026-07-01",
            installments=3,
        )


def test_the_chase_leaves_a_planned_invoice_alone_but_still_shows_it(database: Database) -> None:
    invoice_id = _invoice(database)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    shown = chase_list(database, at="2026-05-20")
    assert [row["plan_next_on"] for row in shown] == ["2026-06-01"]
    assert chase_list(database, at="2026-05-20", skip_planned=True) == []


def test_a_released_plan_puts_the_invoice_back_in_the_run(database: Database) -> None:
    invoice_id = _invoice(database)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    release_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        released_on="2026-05-20",
        reason="the client stopped answering",
    )
    assert plan_for(database, invoice_id=invoice_id) is None
    assert len(chase_list(database, at="2026-05-20", skip_planned=True)) == 1


def test_the_plan_sheet_says_which_installment_is_next(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=10_000, paid_cents=2_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=4,
        every_days=30,
    )
    rows = plans_at(database, at="2026-07-05")
    assert rows[0]["paid_installments"] == 2
    assert rows[0]["next_on"] == "2026-07-31"
    assert rows[0]["next_cents"] == 2_000
    assert rows[0]["outstanding_cents"] == 8_000


def test_a_reminder_can_still_be_recorded_on_a_planned_invoice(database: Database) -> None:
    invoice_id = _invoice(database)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    record_reminder(
        database,
        actor="nour",
        invoice_id=invoice_id,
        sent_on="2026-05-20",
        channel="email",
        note="asked whether the first installment arrived",
    )
    assert chase_list(database, at="2026-05-20")[0]["reminders"] == 1


def test_invoice_plan_reaches_the_service(tmp_path: Path) -> None:
    runner = CliRunner()
    db_path = str(tmp_path / "lab.db")
    assert runner.invoke(main, ["--db", db_path, "db", "init"]).exit_code == 0
    result = runner.invoke(
        main,
        [
            "--db",
            db_path,
            "invoice",
            "plan",
            "inv_not_a_real_id",
            "--agreed-on",
            "2026-05-20",
            "--first-on",
            "2026-06-01",
            "--count",
            "3",
        ],
    )
    assert result.exit_code == 2
    assert "no such invoice" in result.output


def test_a_broken_promise_is_the_shortfall_not_the_balance(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    rows = late_installments(database, at="2026-07-05")
    assert rows[0]["installments_due"] == 2
    assert rows[0]["promised_cents"] == 6_000
    assert rows[0]["shortfall_cents"] == 6_000


def test_money_paid_on_the_schedule_reduces_the_shortfall(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    payment_id = new_id("pay", clock=CLOCK, random_source=lambda _: b"\x09" * 10)
    database.execute(
        """
        INSERT INTO payments (
            id, reference, client_id, received_on, amount_cents, method, status, created_at
        ) VALUES (?, 'PAY-P', ?, '2026-06-02', 3000, 'cash', 'received', ?)
        """,
        (payment_id, CLIENT, NOW),
    )
    database.execute(
        """
        INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at)
        VALUES (?, ?, ?, 3000, ?)
        """,
        (
            new_id("alq", clock=CLOCK, random_source=lambda _: b"\x0a" * 10),
            payment_id,
            invoice_id,
            NOW,
        ),
    )
    rows = late_installments(database, at="2026-07-05")
    assert rows[0]["paid_since_cents"] == 3_000
    assert rows[0]["shortfall_cents"] == 3_000


def test_a_schedule_that_has_not_started_promises_nothing(database: Database) -> None:
    invoice_id = _invoice(database)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    assert late_installments(database, at="2026-05-25") == []


def test_a_plan_can_be_replaced_without_a_window_without_one(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    changed = change_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-08-01",
        installments=2,
        reason="the client missed the first schedule",
    )
    assert changed["installments"] == 2
    assert changed["first_on"] == "2026-08-01"
    live = plan_for(database, invoice_id=invoice_id)
    assert live is not None
    assert live["id"] == changed["id"]


def test_the_replaced_plan_keeps_its_reason(database: Database) -> None:
    invoice_id = _invoice(database)
    first = agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    change_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-07-01",
        installments=4,
        reason="paid late twice",
    )
    row = database.query_one(
        "SELECT released_on, released_reason FROM invoice_plans WHERE id = ?", (first["id"],)
    )
    assert row is not None
    assert row["released_on"] == "2026-05-20"
    assert row["released_reason"] == "paid late twice"


def test_changing_a_plan_that_does_not_exist_is_refused(database: Database) -> None:
    invoice_id = _invoice(database)
    with pytest.raises(RuleViolation, match="not on a plan"):
        change_plan(
            database,
            actor="nour",
            invoice_id=invoice_id,
            agreed_on="2026-05-20",
            first_on="2026-06-01",
            installments=2,
            reason="nothing to replace",
        )


def test_a_replanned_invoice_is_still_left_out_of_the_chase(database: Database) -> None:
    invoice_id = _invoice(database)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    change_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-07-01",
        installments=3,
        reason="new schedule",
    )
    assert chase_list(database, at="2026-05-20", skip_planned=True) == []
    assert chase_list(database, at="2026-05-20")[0]["plan_next_on"] == "2026-07-01"


def test_the_plan_book_reads_the_schedule_forward_by_month(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
        every_days=30,
    )
    rows = plan_book(database, at="2026-05-20", months=4)
    assert sum(row["expected_cents"] for row in rows) == 9_000
    assert sum(row["installments"] for row in rows) == 3
    assert rows[0]["month"] == "2026-06"


def test_the_plan_book_leaves_out_what_has_already_fallen_due(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    rows = plan_book(database, at="2026-07-02", months=3)
    assert sum(row["expected_cents"] for row in rows) == 3_000


def test_a_horizon_of_no_months_is_refused(database: Database) -> None:
    with pytest.raises(InputError, match="at least one month"):
        plan_book(database, at="2026-05-20", months=0)


def test_the_schedule_sheet_names_the_account_and_its_next_payment(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    rows = plan_schedule_by_client(database, at="2026-05-20", months=12)
    assert rows[0]["client"] == "NW-1"
    assert rows[0]["plans"] == 1
    assert rows[0]["installments_left"] == 3
    assert rows[0]["next_on"] == "2026-06-01"
    assert rows[0]["promised_cents"] == 9_000


def test_a_schedule_that_has_run_out_is_not_listed(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    assert plan_schedule_by_client(database, at="2026-09-01") == []


def test_the_horizon_separates_what_is_promised_from_what_is_soon(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    rows = plan_schedule_by_client(database, at="2026-05-20", months=1)
    assert rows[0]["inside_horizon_cents"] == 3_000
    assert rows[0]["promised_cents"] == 9_000


def test_an_installment_is_recorded_as_money_and_an_allocation(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    result = record_installment(
        database,
        actor="nour",
        invoice_id=invoice_id,
        installment=1,
        received_on="2026-05-20",
        method="bank_transfer",
    )
    assert result["amount_cents"] == 3_000
    assert result["outstanding_cents"] == 6_000
    paid = database.scalar(
        "SELECT coalesce(sum(amount_cents), 0) FROM payment_allocations WHERE invoice_id = ?",
        (invoice_id,),
    )
    assert int(str(paid)) == 3_000


def test_an_installment_past_the_end_of_the_schedule_is_refused(database: Database) -> None:
    invoice_id = _invoice(database)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=2,
    )
    with pytest.raises(InputError, match="not on the schedule"):
        record_installment(
            database,
            actor="nour",
            invoice_id=invoice_id,
            installment=3,
            received_on="2026-06-01",
            method="cash",
        )


def test_an_installment_on_an_invoice_that_owes_less_is_refused(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    database.execute("UPDATE invoices SET paid_cents = 8500 WHERE id = ?", (invoice_id,))
    with pytest.raises(RuleViolation, match="owes less"):
        record_installment(
            database,
            actor="nour",
            invoice_id=invoice_id,
            installment=3,
            received_on="2026-06-01",
            method="cash",
        )


def test_the_history_shows_what_was_promised_and_what_arrived(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    record_installment(
        database,
        actor="nour",
        invoice_id=invoice_id,
        installment=1,
        received_on="2026-05-20",
        method="cash",
    )
    rows = plan_history(database, invoice_id=invoice_id)
    assert len(rows) == 1
    assert rows[0]["installments_due"] == 0
    assert rows[0]["paid_cents"] == 3_000
    assert rows[0]["shortfall_cents"] == 0


def test_a_replaced_plan_stays_in_the_history_with_its_reason(database: Database) -> None:
    invoice_id = _invoice(database, total_cents=9_000)
    agree_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-06-01",
        installments=3,
    )
    change_plan(
        database,
        actor="nour",
        invoice_id=invoice_id,
        agreed_on="2026-05-20",
        first_on="2026-08-01",
        installments=2,
        reason="missed the first schedule",
    )
    rows = plan_history(database, invoice_id=invoice_id)
    assert len(rows) == 2
    assert rows[0]["released_reason"] == "missed the first schedule"
    assert rows[1]["released_on"] is None


def test_an_invoice_never_on_a_plan_has_no_history(database: Database) -> None:
    invoice_id = _invoice(database)
    with pytest.raises(RuleViolation, match="never been on a plan"):
        plan_history(database, invoice_id=invoice_id)
