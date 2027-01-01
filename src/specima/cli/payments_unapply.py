"""The allocation commands: where a payment's money goes, and taking it back.

Its own module for the same reason the reconcile command has one: the payment module is at the
size a reader holds in one go, and these are the two commands that move money between a
payment and the invoices it settles.
"""

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import command_scope, emit_record
from specima.money import parse_cents
from specima.store.billing import BillingRepository
from specima.store.db import Database


@click.command("unapply")
@click.option("--allocation", default=None, help="Which allocation to undo if applied twice.")
@click.argument("payment_id")
@click.option("--invoice", "invoice_id", required=True, help="The invoice to take the money off.")
@click.option("--reason", required=True, help="Why the allocation was undone.")
@command_scope(write=True)
def payment_unapply(
    ctx: click.Context,
    database: Database,
    payment_id: str,
    invoice_id: str,
    reason: str,
    allocation: str | None,
) -> None:
    """Take an allocation off an invoice, putting the money back in the payment."""
    with database.transaction():
        result = BillingRepository(database).unapply_allocation(
            actor=ctx.obj["actor"],
            payment_id=payment_id,
            invoice_id=invoice_id,
            reason=reason,
            allocation_id=allocation,
        )
    text = pair_lines(
        [
            ("invoice", result["invoice"]),
            ("amount_cents", result["amount_cents"]),
            ("paid_cents", result["paid_cents"]),
            ("outstanding_cents", result["outstanding_cents"]),
            ("status", result["status"]),
        ]
    )
    emit_for(ctx, result, text=text)


@click.command("split")
@click.argument("payment_id")
@click.option(
    "--line",
    "lines",
    multiple=True,
    required=True,
    help="One invoice and its share, as INVOICE_ID:AMOUNT. Repeat for each invoice.",
)
@command_scope(write=True)
def payment_split(
    ctx: click.Context, database: Database, payment_id: str, lines: tuple[str, ...]
) -> None:
    """Apply one payment across several invoices, all of it or none of it."""
    parsed: list[tuple[str, str]] = []
    for line in lines:
        invoice_id, _, amount = line.partition(":")
        if not invoice_id or not amount:
            raise click.BadParameter("give each line as INVOICE_ID:AMOUNT", param_hint="--line")
        ident = database.scalar("SELECT id FROM invoices WHERE number = ?", (invoice_id.strip(),))
        parsed.append((str(ident or invoice_id.strip()), amount.strip()))
    with database.transaction():
        applied = BillingRepository(database).split_payment(
            actor=ctx.obj["actor"], payment_id=payment_id, lines=parsed
        )
    text = table(applied, ("invoice", "amount_cents", "status", "outstanding_cents"))
    text += f"\napplied {sum(row['amount_cents'] for row in applied)} cents"
    emit_for(ctx, applied, text=text)


APPLY_COLUMNS = ("reference", "client", "unapplied_cents", "applied_cents", "invoices", "note")


@click.command("apply-all")
@click.option("--on", "moment", required=True, help="The day the money arrived, YYYY-MM-DD.")
@click.option("--client", "client_code", default=None, help="Only this client's payments.")
@command_scope(write=True)
def payment_apply_all(
    ctx: click.Context, database: Database, moment: str, client_code: str | None
) -> None:
    """Apply the day's unapplied money to each client's oldest open invoices."""
    rows = BillingRepository(database).apply_day(
        actor=ctx.obj["actor"], on=moment, client_code=client_code
    )
    text = table(rows, APPLY_COLUMNS, empty="nothing unapplied on this day")
    if rows:
        text += (
            f"\napplied {sum(row['applied_cents'] for row in rows)} cents"
            f" across {sum(1 for row in rows if row['applied_cents'])} payments"
        )
    emit_for(ctx, rows, text=text)


@click.command("apply-credit")
@click.option("--client", "client_code", required=True, help="Account code whose money it is.")
@click.option("--invoice", "invoice_id", required=True, help="The invoice to settle.")
@click.option("--amount", default=None, help="Only this much of the balance, e.g. 250.00.")
@command_scope(write=True)
def payment_apply_credit(
    ctx: click.Context,
    database: Database,
    client_code: str,
    invoice_id: str,
    amount: str | None,
) -> None:
    """Spend a client's unapplied money on one invoice, oldest money first."""
    with database.transaction():
        result = BillingRepository(database).apply_credit(
            actor=ctx.obj["actor"],
            client_code=client_code,
            invoice_id=invoice_id,
            amount_cents=None if amount is None else parse_cents(amount),
        )
    emit_record(
        ctx,
        result,
        "invoice",
        "applied_cents",
        "uncovered_cents",
        "outstanding_cents",
        "status",
    )
