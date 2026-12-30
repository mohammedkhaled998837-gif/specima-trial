"""The one command that puts a hand-written charge on a draft invoice.

Its own module because `cli/billing.py` is at the size a reader holds in one go, and
because this is the only invoice command that edits a document the office wrote by hand.
"""

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import command_scope
from specima.money import parse_cents
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.invoice_charges import add_charge_line, remove_line


@click.command("add-line")
@click.argument("invoice_id")
@click.option("--description", required=True, help="What the charge is for.")
@click.option("--amount", required=True, help="Amount to charge, e.g. 40.00.")
@command_scope(write=True)
def invoice_add_line(
    ctx: click.Context, database: Database, invoice_id: str, description: str, amount: str
) -> None:
    """Add a charge - storage, disposal, a courier - to a draft invoice."""
    after = add_charge_line(
        database,
        actor=ctx.obj["actor"],
        invoice_id=invoice_id,
        description=description,
        amount_cents=parse_cents(amount),
    )
    emit_for(
        ctx,
        after,
        text=pair_lines(
            [
                ("invoice", after["invoice"]),
                ("net_cents", after["net_cents"]),
                ("tax_cents", after["tax_cents"]),
                ("total_cents", after["total_cents"]),
            ]
        ),
    )


@click.command("remove-line")
@click.argument("invoice_id")
@click.option("--position", required=True, type=int, help="The line's position on the invoice.")
@command_scope(write=True)
def invoice_remove_line(
    ctx: click.Context, database: Database, invoice_id: str, position: int
) -> None:
    """Take a line off a draft invoice and recompute what it charges."""
    after = remove_line(database, actor=ctx.obj["actor"], invoice_id=invoice_id, position=position)
    emit_for(
        ctx,
        after,
        text=pair_lines(
            [
                ("invoice", after["invoice"]),
                ("position", after["position"]),
                ("net_cents", after["net_cents"]),
                ("tax_cents", after["tax_cents"]),
                ("total_cents", after["total_cents"]),
            ]
        ),
    )


@click.command("late-fee")
@click.argument("invoice_id")
@click.option("--as-of", "as_of", required=True, help="The day the interest is charged to.")
@click.option("--rate-bp", "rate_bp", required=True, type=int, help="Annual rate in basis points.")
@command_scope(write=True)
def invoice_late_fee(
    ctx: click.Context, database: Database, invoice_id: str, as_of: str, rate_bp: int
) -> None:
    """Charge simple interest on an overdue invoice, as its own numbered invoice."""
    with database.transaction():
        fee = BillingRepository(database).late_fee_invoice(
            actor=ctx.obj["actor"], invoice_id=invoice_id, as_of=as_of, rate_bp=rate_bp
        )
    text = pair_lines(
        [
            ("invoice", fee.number),
            ("status", fee.status),
            ("net_cents", fee.net_cents),
            ("tax_cents", fee.tax_cents),
            ("total_cents", fee.total_cents),
            ("due_date", fee.due_date),
        ]
    )
    emit_for(ctx, fee.as_dict(), text=text)
