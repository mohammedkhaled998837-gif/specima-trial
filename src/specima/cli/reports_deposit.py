"""One day's takings by one route, as the slip the bank asks for.

Its own module for the same reason the other report commands have theirs: the walk to the
bank is one day and one route, where the receipts report is a month of every route.
"""

from pathlib import Path

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import command_scope, emit_table, out_option
from specima.store.db import Database
from specima.store.deposit_slip import deposit_slip
from specima.store.payments import PAYMENT_METHODS

SLIP_COLUMNS = ("reference", "client", "received_on", "amount_cents")


@click.command("deposit-slip")
@click.option("--on", "moment", required=True, help="The day the money was received, YYYY-MM-DD.")
@click.option(
    "--method",
    required=True,
    type=click.Choice(list(PAYMENT_METHODS)),
    help="The route the money is being banked by.",
)
@out_option("Write the slip here as a delimited file.")
@command_scope(write=False)
def report_deposit_slip(
    ctx: click.Context, database: Database, moment: str, method: str, target: Path | None
) -> None:
    """The day's receipts by one route, with the total that has to match the envelope."""
    slip = deposit_slip(database, on=moment, method=method)
    items = slip["items"]
    if target is not None:
        emit_table(ctx, items, SLIP_COLUMNS, target=target, empty="nothing to bank")
        return
    header = pair_lines(
        [
            ("day", slip["day"]),
            ("method", slip["method"]),
            ("payments", slip["payments"]),
            ("total_cents", slip["total_cents"]),
        ]
    )
    text = header + "\n" + table(items, SLIP_COLUMNS, empty="nothing received on this day")
    emit_for(ctx, slip, text=text)
