"""Reconciling one day's receipts against the statement line that should match them.

Its own module for the same reason the other payment commands have theirs: the payment
module is at the size a reader holds in one go, and this is its own question.
"""

from pathlib import Path

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import command_scope, emit_table, out_option
from specima.errors import InputError, RefusedAnswer
from specima.money import parse_cents
from specima.store.db import Database
from specima.store.payments import PAYMENT_METHODS
from specima.store.reconcile import reconcile_all, reconcile_day

ROUTE_COLUMNS = (
    "method",
    "payments",
    "recorded_cents",
    "statement_cents",
    "difference_cents",
    "matches",
)

ROUTE_COLUMNS = (
    "method",
    "payments",
    "recorded_cents",
    "statement_cents",
    "difference_cents",
    "matches",
)
ITEM_COLUMNS = ("reference", "client", "received_on", "amount_cents")


@click.command("reconcile")
@click.option("--on", "moment", required=True, help="The day the statement covers, YYYY-MM-DD.")
@click.option(
    "--method",
    required=True,
    type=click.Choice(list(PAYMENT_METHODS)),
    help="The route the statement line is for.",
)
@click.option("--total", "statement", required=True, help="What the statement says arrived.")
@click.option(
    "--tolerate", "tolerance", default="0.00", show_default=True, help="A gap to call a match."
)
@out_option("Write the ledger's payments here as a delimited file.")
@command_scope(write=False)
def payment_reconcile(
    ctx: click.Context,
    database: Database,
    moment: str,
    method: str,
    statement: str,
    tolerance: str,
    target: Path | None,
) -> None:
    """Compare a statement line against the day's recorded receipts for one route."""
    result = reconcile_day(
        database,
        on=moment,
        method=method,
        statement_cents=parse_cents(statement),
        tolerance_cents=parse_cents(tolerance),
    )
    if target is not None:
        emit_table(ctx, result["items"], ITEM_COLUMNS, target=target, empty="nothing received")
        return
    text = pair_lines(
        [
            ("day", result["day"]),
            ("method", result["method"]),
            ("payments", result["payments"]),
            ("statement_cents", result["statement_cents"]),
            ("recorded_cents", result["recorded_cents"]),
            ("difference_cents", result["difference_cents"]),
            ("verdict", "matches" if result["matches"] else "does not match"),
        ]
    )
    text += "\n" + table(result["items"], ITEM_COLUMNS, empty="nothing received on this day")
    emit_for(ctx, result, text=text)
    if not result["matches"]:
        raise RefusedAnswer(
            "the statement and the receipts do not agree",
            day=result["day"],
            method=result["method"],
            difference_cents=result["difference_cents"],
            tolerance_cents=result["tolerance_cents"],
        )


@click.command("reconcile-all")
@click.option("--on", "moment", required=True, help="The day the statement covers, YYYY-MM-DD.")
@click.option(
    "--line",
    "lines",
    multiple=True,
    help="A statement line as METHOD:AMOUNT, e.g. bank_transfer:1250.00. Repeatable.",
)
@click.option(
    "--tolerate", "tolerance", default="0.00", show_default=True, help="A gap to call a match."
)
@out_option("Write every route here as a delimited file.")
@command_scope(write=False)
def payment_reconcile_all(
    ctx: click.Context,
    database: Database,
    moment: str,
    lines: tuple[str, ...],
    tolerance: str,
    target: Path | None,
) -> None:
    """Reconcile one day across every route, comparing only the lines that were given."""
    statement = {method: parse_cents(amount) for method, amount in _split_lines(lines)}
    result = reconcile_all(
        database,
        on=moment,
        statement=statement,
        tolerance_cents=parse_cents(tolerance),
    )
    if target is not None:
        emit_table(ctx, result["items"], ROUTE_COLUMNS, target=target, empty="nothing received")
        return
    text = pair_lines(
        [
            ("day", result["day"]),
            ("routes", result["routes"]),
            ("compared", result["compared"]),
            ("recorded_cents", result["recorded_cents"]),
            ("difference_cents", result["difference_cents"]),
            ("verdict", "matches" if result["matches"] else "does not match"),
        ]
    )
    text += "\n" + table(result["items"], ROUTE_COLUMNS, empty="nothing received on this day")
    emit_for(ctx, result, text=text)
    if not result["matches"]:
        raise RefusedAnswer(
            "the statement and the receipts do not agree",
            day=result["day"],
            difference_cents=result["difference_cents"],
            tolerance_cents=result["tolerance_cents"],
        )


def _split_lines(lines: tuple[str, ...]) -> list[tuple[str, str]]:
    """Split METHOD:AMOUNT arguments, refusing a line that is not shaped like one."""
    pairs: list[tuple[str, str]] = []
    for line in lines:
        method, separator, amount = line.partition(":")
        if not separator or not method or not amount:
            raise InputError("a statement line is METHOD:AMOUNT", line=line)
        pairs.append((method.strip(), amount.strip()))
    return pairs
