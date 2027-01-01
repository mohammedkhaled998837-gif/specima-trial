"""Payment commands: money received, where it went, and taking it back.

Their own module because they are their own family of commands over their own
store module: `cli/billing.py` answers for invoices, this one for the cash that
settles them.
"""

from pathlib import Path

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import (
    command_scope,
    emit_record,
    emit_table,
    out_option,
    require_found,
)
from specima.store.billing import BillingRepository
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.payment_ledger import (
    list_payments,
    receipt_for,
    transfer_payment,
    unapplied_payments,
)
from specima.store.payment_receipts import refunds_for


@click.group()
def payment() -> None:
    """Money received from clients."""


@payment.command("record")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--amount", required=True, help="Amount received, e.g. 1250.00.")
@click.option(
    "--method",
    required=True,
    type=click.Choice(["bank_transfer", "card", "cash", "cheque", "other"]),
)
@click.option("--received-on", required=True, help="Date the money arrived, YYYY-MM-DD.")
@click.option("--reference", required=True, help="Bank or receipt reference.")
@command_scope(write=True)
def payment_record(
    ctx: click.Context,
    database: Database,
    client_code: str,
    amount: str,
    method: str,
    received_on: str,
    reference: str,
) -> None:
    """Record money received from a client."""
    client = require_found(
        ClientRepository(database).by_code_or_fail(client_code),
        "no such client",
        code=client_code,
    )
    with database.transaction():
        payment_id = BillingRepository(database).record_payment(
            actor=ctx.obj["actor"],
            client_id=client.id,
            amount=amount,
            method=method,
            received_on=received_on,
            reference=reference,
        )
    emit_for(ctx, {"id": payment_id}, text=pair_lines([("id", payment_id)]))


@payment.command("allocate")
@click.argument("payment_id")
@click.option("--invoice", "invoice_id", required=True, help="Identifier of the invoice.")
@click.option("--amount", required=True, help="Amount to apply, e.g. 500.00.")
@command_scope(write=True)
def payment_allocate(
    ctx: click.Context, database: Database, payment_id: str, invoice_id: str, amount: str
) -> None:
    """Apply part of a payment to an invoice."""
    invoice_after = BillingRepository(database).allocate(
        actor=ctx.obj["actor"],
        payment_id=payment_id,
        invoice_id=invoice_id,
        amount=amount,
    )
    emit_record(
        ctx, invoice_after, "number", "status", "paid_cents", "credited_cents", "outstanding_cents"
    )


PAYMENT_COLUMNS = (
    "reference",
    "received_on",
    "amount_cents",
    "allocated_cents",
    "unapplied_cents",
)


@payment.command("list")
@click.option("--client", "client_code", default=None, help="Only this client's payments.")
@click.option("--from", "since", default=None, help="Only payments received from this day.")
@click.option("--to", "until", default=None, help="Only payments received up to this day.")
@out_option("Write the payments here as a delimited file.")
@command_scope(write=False)
def payment_list(
    ctx: click.Context,
    database: Database,
    client_code: str | None,
    since: str | None,
    until: str | None,
    target: Path | None,
) -> None:
    """Payments received, with the amount still unapplied."""
    rows = list_payments(database, client_code=client_code, since=since, until=until)
    emit_table(ctx, rows, PAYMENT_COLUMNS, target=target, empty="no payments recorded")


@payment.command("reverse")
@click.argument("payment_id")
@click.option("--reason", required=True, help="Why the money is no longer there.")
@command_scope(write=True)
def payment_reverse(ctx: click.Context, database: Database, payment_id: str, reason: str) -> None:
    """Reverse a payment that never reached an invoice."""
    reversed_payment = BillingRepository(database).reverse_payment(
        actor=ctx.obj["actor"], payment_id=payment_id, reason=reason
    )
    emit_for(ctx, reversed_payment, text=pair_lines(list(reversed_payment.items())))


@payment.command("allocations")
@click.argument("payment_id")
@command_scope(write=False)
def payment_allocations(ctx: click.Context, database: Database, payment_id: str) -> None:
    """Show where one payment went."""
    rows = BillingRepository(database).allocations(payment_id)
    emit_table(
        ctx,
        rows,
        ("invoice", "status", "amount_cents", "allocated_at"),
        empty="this payment has not been allocated",
    )


@payment.command("receipt")
@click.argument("payment_id")
@command_scope(write=False)
def payment_receipt(ctx: click.Context, database: Database, payment_id: str) -> None:
    """Show one payment as a receipt: who paid, how, and what it settled."""
    receipt = receipt_for(database, payment_id=payment_id)
    text = pair_lines(
        [
            ("receipt", receipt["reference"]),
            ("client", f"{receipt['client']} {receipt['client_name']}"),
            ("received", receipt["received_on"]),
            ("method", receipt["method"]),
            ("amount_cents", receipt["amount_cents"]),
            ("unapplied_cents", receipt["unapplied_cents"]),
        ]
    )
    if receipt["applied_to"]:
        text += "\n" + table(
            receipt["applied_to"],
            ["invoice", "amount_cents", "allocated_at"],
            empty="nothing applied",
        )
    emit_for(ctx, receipt, text=text)


@payment.command("apply-oldest")
@click.argument("payment_id")
@command_scope(write=True)
def payment_apply_oldest(ctx: click.Context, database: Database, payment_id: str) -> None:
    """Apply a payment to the client's oldest open invoices, in due-date order."""
    applied = BillingRepository(database).apply_to_oldest(
        actor=ctx.obj["actor"], payment_id=payment_id
    )
    emit_table(
        ctx,
        applied,
        ("invoice", "amount_cents"),
        empty="nothing was open to apply the payment to",
    )


@payment.command("refund")
@click.argument("payment_id")
@click.option("--amount", required=True, help="Amount to send back, e.g. 250.00.")
@click.option(
    "--method",
    required=True,
    type=click.Choice(["bank_transfer", "card", "cash", "cheque", "other"]),
)
@click.option("--refunded-on", required=True, help="Day the money left, YYYY-MM-DD.")
@click.option("--reason", required=True, help="Why the money went back.")
@command_scope(write=True)
def payment_refund(
    ctx: click.Context,
    database: Database,
    payment_id: str,
    amount: str,
    method: str,
    refunded_on: str,
    reason: str,
) -> None:
    """Send part of a payment back to the client."""
    with database.transaction():
        refund = BillingRepository(database).refund_payment(
            actor=ctx.obj["actor"],
            payment_id=payment_id,
            amount=amount,
            method=method,
            refunded_on=refunded_on,
            reason=reason,
        )
    text = pair_lines(
        [
            ("refund", refund["id"]),
            ("payment", refund["payment_id"]),
            ("amount_cents", refund["amount_cents"]),
            ("refunded_cents", refund["refunded_cents"]),
            ("unapplied_cents", refund["unapplied_cents"]),
        ]
    )
    emit_for(ctx, refund, text=text)


REFUND_COLUMNS = ("refunded_on", "method", "reason", "amount_cents")


@payment.command("refunds")
@click.argument("payment_id")
@command_scope(write=False)
def payment_refunds(ctx: click.Context, database: Database, payment_id: str) -> None:
    """Every refund paid out of one payment, oldest first."""
    rows = refunds_for(database, payment_id=payment_id)
    text = table(rows, REFUND_COLUMNS, empty="nothing refunded from this payment")
    if rows:
        text += f"\nrefunded {sum(row['amount_cents'] for row in rows)} cents"
    emit_for(ctx, rows, text=text)


@payment.command("unapplied")
@click.option("--client", "client_code", default=None, help="Only this client's payments.")
@click.option(
    "--min-days",
    default=0,
    show_default=True,
    type=int,
    help="Only money held at least this many days.",
)
@out_option("Write the list here as a delimited file.")
@command_scope(write=False)
def payment_unapplied(
    ctx: click.Context,
    database: Database,
    client_code: str | None,
    min_days: int,
    target: Path | None,
) -> None:
    """Money that arrived and no invoice has claimed yet."""
    rows = unapplied_payments(database, client_code=client_code, min_days=min_days)
    if target is not None:
        emit_table(
            ctx,
            rows,
            ("client", "reference", "received_on", "amount_cents", "unapplied_cents"),
            target=target,
            empty="nothing unapplied",
        )
        return
    text = table(
        rows,
        ("client", "reference", "received_on", "amount_cents", "unapplied_cents"),
        empty="nothing unapplied",
    )
    if rows:
        text += f"\nunapplied total {sum(row['unapplied_cents'] for row in rows)} cents"
    emit_for(ctx, rows, text=text)


@payment.command("transfer")
@click.argument("payment_id")
@click.option(
    "--to-client", "to_client_code", required=True, help="Code of the client it belongs to."
)
@click.option("--reason", required=True, help="Why the money is being moved.")
@command_scope(write=True)
def payment_transfer(
    ctx: click.Context, database: Database, payment_id: str, to_client_code: str, reason: str
) -> None:
    """Move a payment to the client it actually belongs to.

    The row keeps its identity, its reference and its date; only the client changes, so the
    receipt the client already has still matches the ledger. Only money nothing has claimed
    can move: an applied or partly refunded payment is refused.
    """
    moved = transfer_payment(
        database,
        actor=ctx.obj["actor"],
        payment_id=payment_id,
        to_client_code=to_client_code,
        reason=reason,
    )
    emit_for(
        ctx,
        [moved],
        text=(
            f"{moved['reference']}: {moved['amount_cents']} cents from"
            f" {moved['from_client']} to {moved['to_client']} - {moved['reason']}"
        ),
    )


@payment.command("credit-refund")
@click.option("--client", "client_code", required=True, help="Account code holding the credit.")
@click.option("--amount", required=True, help="How much to send back, e.g. 250.00.")
@click.option("--method", required=True, help="How it goes back, e.g. bank_transfer.")
@click.option("--on", "refunded_on", required=True, help="The day it was sent, YYYY-MM-DD.")
@click.option("--reason", required=True, help="Why the money went back.")
@command_scope(write=True)
def payment_credit_refund(
    ctx: click.Context,
    database: Database,
    client_code: str,
    amount: str,
    method: str,
    refunded_on: str,
    reason: str,
) -> None:
    """Send money back out of a client's unapplied credit, oldest money first."""
    with database.transaction():
        result = BillingRepository(database).refund_from_credit(
            actor=ctx.obj["actor"],
            client_code=client_code,
            amount=amount,
            method=method,
            refunded_on=refunded_on,
            reason=reason,
        )
    text = pair_lines(
        [
            ("client", result["client"]),
            ("amount_cents", result["amount_cents"]),
            ("payments", len(result["refunded"])),
            ("credit_left_cents", result["credit_left_cents"]),
        ]
    )
    emit_for(ctx, result, text=text)
