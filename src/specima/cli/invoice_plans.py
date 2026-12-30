"""The payment-plan commands: the schedule the office agreed instead of chasing.

Its own module because the plan family is its own job over its own store module: agreeing a
schedule, listing the live ones, replacing one, ending one, and reading them forward by month.
The whole-book chase that used to share this module is in `cli/invoice_chase.py`.
"""

from pathlib import Path
from typing import Any

import click

from specima.cli.render import emit_for
from specima.cli.support import (
    ReportSpec,
    command_scope,
    emit_record,
    moment_report,
    out_option,
    report_table,
)
from specima.store.db import Database
from specima.store.plan_reports import (
    late_installments,
    plan_book,
    plan_history,
    plan_schedule_by_client,
    plans_at,
)
from specima.store.plans import agree_plan, change_plan, record_installment, release_plan

SCHEDULE_COLUMNS = ("number", "due_on", "amount_cents")
SCHEDULE_ACCOUNT_COLUMNS = (
    "client",
    "name",
    "plans",
    "installments_left",
    "next_on",
    "inside_horizon_cents",
    "promised_cents",
)
HISTORY_COLUMNS = (
    "agreed_on",
    "first_on",
    "installments",
    "amount_cents",
    "installments_due",
    "promised_cents",
    "paid_cents",
    "shortfall_cents",
    "released_on",
    "released_reason",
)
SHORTFALL_COLUMNS = (
    "invoice",
    "client",
    "agreed_on",
    "installments_due",
    "promised_cents",
    "paid_since_cents",
    "shortfall_cents",
    "oldest_unpaid_on",
)
PLAN_COLUMNS = (
    "invoice",
    "client",
    "agreed_on",
    "installments",
    "every_days",
    "amount_cents",
    "paid_installments",
    "next_on",
    "next_cents",
    "outstanding_cents",
)


@click.command("plan")
@click.argument("invoice_id")
@click.option("--agreed-on", required=True, help="The day the arrangement was agreed, YYYY-MM-DD.")
@click.option("--first-on", required=True, help="The day the first installment is due.")
@click.option("--count", "installments", required=True, type=int, help="How many installments.")
@click.option(
    "--every-days", default=30, show_default=True, type=int, help="Days between installments."
)
@click.option("--note", default=None, help="What was agreed, in the office's own words.")
@out_option("Write the schedule here as a delimited file.")
@command_scope(write=True)
def invoice_plan(
    ctx: click.Context,
    database: Database,
    invoice_id: str,
    agreed_on: str,
    first_on: str,
    installments: int,
    every_days: int,
    note: str | None,
    target: Path | None,
) -> None:
    """Put an invoice on a payment schedule and print the dates it promises."""
    plan = agree_plan(
        database,
        actor=ctx.obj["actor"],
        invoice_id=invoice_id,
        agreed_on=agreed_on,
        first_on=first_on,
        installments=installments,
        every_days=every_days,
        note=note,
    )
    report_table(
        ctx,
        plan["schedule"],
        SCHEDULE_COLUMNS,
        target=target,
        empty="nothing to schedule",
        footer=lambda _rows: (
            f"\n{plan['invoice']} on a plan: {plan['amount_cents']} cents"
            f" over {plan['installments']} installments, first on {plan['first_on']}"
        ),
    )


def _plans_total(rows: Any) -> str:
    owed = sum(int(row["outstanding_cents"]) for row in rows)
    return f"\n{len(rows)} plans, {owed} cents owed"


def _shortfall_total(rows: Any) -> str:
    behind = sum(int(row["shortfall_cents"]) for row in rows)
    return f"\n{len(rows)} plans behind: {behind} cents promised and not paid"


invoice_plans = moment_report(
    ReportSpec(
        "plans",
        plans_at,
        PLAN_COLUMNS,
        "nothing on a plan",
        "Every live payment plan, with the installment due next and what is still owed.",
        "Write the list here as a delimited file.",
        footer=_plans_total,
        client_help="Only this client's plans.",
    )
)

report_plan_shortfall = moment_report(
    ReportSpec(
        "plan-shortfall",
        late_installments,
        SHORTFALL_COLUMNS,
        "every plan is being kept to",
        "Installments a plan promised by a day that the money has not covered.",
        "Write the table here as a delimited file.",
        footer=_shortfall_total,
        client_help="Only this client's plans.",
    )
)


@click.command("plan-release")
@click.argument("invoice_id")
@click.option("--on", "moment", required=True, help="The day the plan was ended, YYYY-MM-DD.")
@click.option("--reason", required=True, help="Why the schedule stopped.")
@command_scope(write=True)
def invoice_plan_release(
    ctx: click.Context, database: Database, invoice_id: str, moment: str, reason: str
) -> None:
    """End a payment plan, so the invoice is chased again."""
    plan = release_plan(
        database,
        actor=ctx.obj["actor"],
        invoice_id=invoice_id,
        released_on=moment,
        reason=reason,
    )
    emit_for(
        ctx,
        [plan],
        text=f"{plan['invoice']} released from its plan on {plan['released_on']}: {plan['reason']}",
    )


@click.command("plan-change")
@click.argument("invoice_id")
@click.option("--agreed-on", required=True, help="The day the new arrangement was agreed.")
@click.option("--first-on", required=True, help="The day its first installment is due.")
@click.option("--count", "installments", required=True, type=int, help="How many installments.")
@click.option(
    "--every-days", default=30, show_default=True, type=int, help="Days between installments."
)
@click.option("--reason", required=True, help="Why the old schedule was replaced.")
@click.option("--note", default=None, help="What was agreed, in the office's own words.")
@out_option("Write the new schedule here as a delimited file.")
@command_scope(write=True)
def invoice_plan_change(
    ctx: click.Context,
    database: Database,
    invoice_id: str,
    agreed_on: str,
    first_on: str,
    installments: int,
    every_days: int,
    reason: str,
    note: str | None,
    target: Path | None,
) -> None:
    """Replace the plan on an invoice: the old one ends as the new one starts."""
    plan = change_plan(
        database,
        actor=ctx.obj["actor"],
        invoice_id=invoice_id,
        agreed_on=agreed_on,
        first_on=first_on,
        installments=installments,
        every_days=every_days,
        reason=reason,
        note=note,
    )
    report_table(
        ctx,
        plan["schedule"],
        SCHEDULE_COLUMNS,
        target=target,
        empty="nothing to schedule",
        footer=lambda _rows: (
            f"\n{plan['invoice']} re-planned: {plan['amount_cents']} cents"
            f" over {plan['installments']} installments, first on {plan['first_on']}"
        ),
    )


@click.command("plan-book")
@click.option("--at", "moment", required=True, help="The day to read the plans forward from.")
@click.option("--months", default=6, show_default=True, type=int, help="How far ahead to read.")
@click.option("--client", "client_code", default=None, help="Only this client's plans.")
@out_option("Write the months here as a delimited file.")
@command_scope(write=False)
def report_plan_book(
    ctx: click.Context,
    database: Database,
    moment: str,
    months: int,
    client_code: str | None,
    target: Path | None,
) -> None:
    """The money the payment plans promise, month by month."""
    report_table(
        ctx,
        plan_book(database, at=moment, months=months, client_code=client_code),
        ("month", "installments", "plans", "expected_cents"),
        target=target,
        empty="no installment falls inside that horizon",
        footer=lambda rows: (
            f"\n{len(rows)} months, {sum(row['expected_cents'] for row in rows)} cents promised"
        ),
    )


@click.command("plan-schedule")
@click.option("--at", "moment", required=True, help="The day to read the schedules from.")
@click.option("--months", default=12, show_default=True, type=int, help="How far ahead to read.")
@out_option("Write the accounts here as a delimited file.")
@command_scope(write=False)
def report_plan_schedule(
    ctx: click.Context, database: Database, moment: str, months: int, target: Path | None
) -> None:
    """What the plans promise each account, and when its next payment is due."""
    rows = plan_schedule_by_client(database, at=moment, months=months)
    promised = sum(row["promised_cents"] for row in rows)
    total = f"\n{len(rows)} accounts, {promised} cents promised in all"
    report_table(
        ctx,
        rows,
        SCHEDULE_ACCOUNT_COLUMNS,
        target=target,
        empty="no account has a schedule running",
        footer=lambda _rows: total,
    )


@click.command("plan-record")
@click.argument("invoice_id")
@click.option("--installment", required=True, type=int, help="Which installment arrived, from 1.")
@click.option("--on", "received_on", required=True, help="The day the money arrived, YYYY-MM-DD.")
@click.option("--method", required=True, help="How it arrived, e.g. bank_transfer.")
@click.option("--reference", default=None, help="The client's own reference, if they gave one.")
@command_scope(write=True)
def invoice_plan_record(
    ctx: click.Context,
    database: Database,
    invoice_id: str,
    installment: int,
    received_on: str,
    method: str,
    reference: str | None,
) -> None:
    """Record one installment of a plan: the payment and the allocation, in one step."""
    with database.transaction():
        result = record_installment(
            database,
            actor=ctx.obj["actor"],
            invoice_id=invoice_id,
            installment=installment,
            received_on=received_on,
            method=method,
            reference=reference,
        )
    emit_record(
        ctx,
        result,
        "invoice",
        "installment",
        "due_on",
        "amount_cents",
        "outstanding_cents",
        "status",
    )


@click.command("plan-history")
@click.argument("invoice_id")
@out_option("Write the arrangements here as a delimited file.")
@command_scope(write=False)
def report_plan_history(
    ctx: click.Context, database: Database, invoice_id: str, target: Path | None
) -> None:
    """Every arrangement one invoice has been on, and how each one went."""
    rows = plan_history(database, invoice_id=invoice_id)
    shortfall = sum(row["shortfall_cents"] for row in rows)
    total = f"\n{len(rows)} arrangements, {shortfall} cents promised and not paid"
    report_table(
        ctx,
        rows,
        HISTORY_COLUMNS,
        target=target,
        empty="no arrangement was ever recorded",
        footer=lambda _rows: total,
    )
