"""The early-settlement discount: a numbered credit note, not a hidden negative line.

Its own module for the same reason the write-off command has one: it is a decision about an
invoice, not a new invoice, and the invoice module is at the size a reader holds in one go.
"""

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import command_scope
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.discounts import apply_discount


def _basis_points(percent: str) -> int:
    """A percentage written the way a person writes it - 2.5 - in hundredths of a percent."""
    try:
        return round(float(percent.strip()) * 100)
    except ValueError as error:
        raise click.BadParameter("give a percentage, e.g. 2.5") from error


@click.command("discount")
@click.argument("invoice_id")
@click.option("--percent", required=True, help="The discount, e.g. 2.5 for two and a half percent.")
@click.option("--reason", required=True, help="Why the discount was given.")
@click.option("--issued-on", required=True, help="The day the credit note carries, YYYY-MM-DD.")
@command_scope(write=True)
def invoice_discount(
    ctx: click.Context,
    database: Database,
    invoice_id: str,
    percent: str,
    reason: str,
    issued_on: str,
) -> None:
    """Credit a percentage of what an invoice still owes, as a numbered credit note."""
    with database.transaction():
        credited = apply_discount(
            BillingRepository(database),
            actor=ctx.obj["actor"],
            invoice_id=invoice_id,
            basis_points=_basis_points(percent),
            reason=reason,
            issued_on=issued_on,
        )
    text = pair_lines(
        [
            ("invoice", credited.number),
            ("status", credited.status),
            ("total_cents", credited.total_cents),
            ("credited_cents", credited.credited_cents),
            ("outstanding_cents", credited.outstanding_cents),
        ]
    )
    emit_for(ctx, credited.as_dict(), text=text)
