"""The collection commands: the statement, the chase list, the reminders and the ledger.

One client's account read as a story - what was invoiced, credited and paid, what is overdue,
what was chased, and every movement in order - kept together because they are read together,
in that order, when a client rings about their balance.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import click

from specima.cli.render import emit_for, table
from specima.cli.reports_money import CLIENT_HELP
from specima.cli.support import command_scope, emit_table, out_option, report_table
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.money_reports import late_fees
from specima.store.reminders import chase_effect, chase_list, reminders_in_window
from specima.store.settlement import settlement_days
from specima.store.statements import client_ledger, client_statement


@click.command("statement")
@click.option("--client", "client_code", required=True, help=CLIENT_HELP)
@click.option("--from", "since", required=True, help="First day of the statement, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the statement, YYYY-MM-DD.")
@out_option("Write the statement here as a delimited file for the client.")
@command_scope(write=False)
def report_statement(
    ctx: click.Context,
    database: Database,
    client_code: str,
    since: str,
    until: str,
    target: Path | None,
) -> None:
    """What a client was invoiced, credited and paid in a window, and what is left."""
    statement = client_statement(database, client_code=client_code, since=since, until=until)
    rows = [
        {"line": "opening", "amount_cents": statement["opening_cents"]},
        {"line": "invoiced", "amount_cents": statement["invoiced_cents"]},
        {"line": "credited", "amount_cents": statement["credited_cents"]},
        {"line": "paid", "amount_cents": statement["paid_cents"]},
        {"line": "unapplied", "amount_cents": statement["unapplied_cents"]},
        {"line": "closing", "amount_cents": statement["closing_cents"]},
    ]
    if target is not None:
        emit_table(ctx, rows, ("line", "amount_cents"), target=target, empty="nothing")
        return
    emit_for(ctx, statement, text=table(rows, ["line", "amount_cents"]))


CHASE_COLUMNS = (
    "invoice",
    "client",
    "due_date",
    "days_overdue",
    "outstanding_cents",
    "last_reminder_on",
    "reminders",
)


@click.command("chase")
@click.option("--at", "moment", required=True, help="Day to judge lateness at, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's invoices.")
@out_option("Write the list here as a delimited file for the credit controller.")
@command_scope(write=False)
def report_chase(
    ctx: click.Context,
    database: Database,
    moment: str,
    client_code: str | None,
    target: Path | None,
) -> None:
    """Overdue invoices, oldest debt first, with when each was last chased."""
    client_id = None
    if client_code is not None:
        client_id = ClientRepository(database).by_code_or_fail(client_code).id
    rows = chase_list(database, at=moment, client_id=client_id)
    if target is not None:
        emit_table(ctx, rows, CHASE_COLUMNS, target=target, empty="nothing overdue")
        return
    emit_for(
        ctx,
        rows,
        text=table(rows, CHASE_COLUMNS, empty="nothing overdue"),
    )


REMINDER_COLUMNS = (
    "sent_on",
    "invoice",
    "client",
    "channel",
    "reminders",
    "outstanding_cents",
    "paid_after",
    "note",
)


@click.command("reminders")
@click.option("--from", "since", required=True, help="First day of the window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the window, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's reminders.")
@out_option("Write the log here as a delimited file.")
@command_scope(write=False)
def report_reminders(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    client_code: str | None,
    target: Path | None,
) -> None:
    """Every reminder recorded in a window, and whether the invoice was paid after it."""
    rows = reminders_in_window(database, since=since, until=until, client_code=client_code)
    if target is not None:
        emit_table(ctx, rows, REMINDER_COLUMNS, target=target, empty="nothing chased")
        return
    text = table(rows, REMINDER_COLUMNS, empty="nothing chased in this window")
    if rows:
        settled = [row for row in rows if row["paid_after"]]
        text += (
            f"\n{len(settled)} of {len(rows)} reminders were followed by payment"
            f", {sum(row['outstanding_cents'] for row in rows if not row['paid_after'])} cents"
            " still owed on the rest"
        )
    emit_for(ctx, rows, text=text)


LATE_FEE_COLUMNS = (
    "day",
    "fee_invoice",
    "client",
    "charged_for",
    "days_late",
    "rate_bp",
    "amount_cents",
)


@click.command("late-fees")
@click.option("--from", "since", required=True, help="First day of the window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the window, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's fees.")
@out_option("Write the list here as a delimited file.")
@command_scope(write=False)
def report_late_fees(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    client_code: str | None,
    target: Path | None,
) -> None:
    """Interest charged on overdue invoices in a window, with what each fee was for."""
    rows = late_fees(database, since=since, until=until, client_code=client_code)
    if target is not None:
        emit_table(ctx, rows, LATE_FEE_COLUMNS, target=target, empty="nothing charged")
        return
    text = table(rows, LATE_FEE_COLUMNS, empty="nothing charged in this window")
    if rows:
        text += f"\ncharged {sum(row['total_cents'] for row in rows)} cents in {len(rows)} fees"
    emit_for(ctx, rows, text=text)


LEDGER_COLUMNS = ("day", "document", "kind", "amount_cents", "balance_cents")


@click.command("ledger")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--from", "since", required=True, help="First day of the ledger, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the ledger, YYYY-MM-DD.")
@out_option("Write the ledger here as a delimited file for the client.")
@command_scope(write=False)
def report_ledger(
    ctx: click.Context,
    database: Database,
    client_code: str,
    since: str,
    until: str,
    target: Path | None,
) -> None:
    """One document per row, oldest first, with the balance running behind it."""
    rows = client_ledger(database, client_code=client_code, since=since, until=until)
    report_table(
        ctx,
        rows,
        LEDGER_COLUMNS,
        target=target,
        empty="nothing on this account in this window",
        footer=lambda rows: f"\nclosing {rows[-1]['balance_cents']} cents",
    )


CHASE_EFFECT_COLUMNS = (
    "client",
    "name",
    "reminders",
    "invoices",
    "paid_after",
    "still_open",
    "paid_bp",
    "mean_days",
)


@click.command("chase-effect")
@click.option("--from", "since", required=True, help="First day of the window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the window, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's reminders.")
@out_option("Write the accounts here as a delimited file.")
@command_scope(write=False)
def report_chase_effect(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    client_code: str | None,
    target: Path | None,
) -> None:
    """Which accounts pay after a reminder, and which ones never do."""
    rows = chase_effect(database, since=since, until=until, client_code=client_code)
    report_table(
        ctx,
        rows,
        CHASE_EFFECT_COLUMNS,
        target=target,
        empty="nothing was chased in this window",
        footer=_chase_footer,
    )


def _chase_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How many of the chased invoices were settled after the reminder."""
    invoices = sum(int(str(row["invoices"])) for row in rows)
    paid = sum(int(str(row["paid_after"])) for row in rows)
    return f"\n{paid} of {invoices} chased invoices were paid after the reminder"


SETTLEMENT_COLUMNS = (
    "invoice",
    "client",
    "name",
    "issued_on",
    "settled_on",
    "settled",
    "days",
    "total_cents",
    "paid_cents",
)


@click.command("settlement-days")
@click.option("--from", "since", required=True, help="First day of the issue window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the issue window, YYYY-MM-DD.")
@click.option("--at", "moment", required=True, help="The day to age open invoices at, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's invoices.")
@click.option(
    "--min-days",
    "min_days",
    default=0,
    show_default=True,
    help="Only invoices that waited at least this long.",
)
@out_option("Write the invoices here as a delimited file.")
@command_scope(write=False)
def report_settlement_days(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    moment: str,
    client_code: str | None,
    min_days: int,
    target: Path | None,
) -> None:
    """How long each invoice of a window took to be paid, the slowest first."""
    rows = settlement_days(
        database,
        since=since,
        until=until,
        at=moment,
        client_code=client_code,
        min_days=min_days,
    )
    report_table(
        ctx,
        rows,
        SETTLEMENT_COLUMNS,
        target=target,
        empty="no invoice was issued in this window",
        footer=_settlement_footer,
    )


def _settlement_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How many of the listed invoices are still open."""
    open_rows = [row for row in rows if row["settled"] == "no"]
    return f"\n{len(open_rows)} of {len(rows)} invoices still open"
