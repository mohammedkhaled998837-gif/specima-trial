"""The provision reports: what the overdue book is worth less than it says.

The rates are a judgement somebody made, so the commands that read them are kept with the
reports that explain them rather than with the reports that count the debt.
"""

from decimal import Decimal, InvalidOperation
from pathlib import Path

import click

from specima.cli.support import command_scope, out_option, report_table
from specima.errors import InputError
from specima.store.db import Database
from specima.store.provision import provision, provision_movement

CLIENT_HELP = "Account code of the client."


@click.command("provision")
@click.option("--at", "moment", required=True, help="Date to provision the book at, YYYY-MM-DD.")
@click.option(
    "--rate",
    "rates",
    multiple=True,
    help="A bucket's rate as BUCKET:PERCENT, e.g. 90+:75. Repeatable.",
)
@click.option("--client", "client_code", default=None, help=CLIENT_HELP)
@out_option("Write the buckets here as a delimited file.")
@command_scope(write=False)
def report_provision(
    ctx: click.Context,
    database: Database,
    moment: str,
    rates: tuple[str, ...],
    client_code: str | None,
    target: Path | None,
) -> None:
    """What the overdue book is worth less than it says, bucket by bucket."""
    result = provision(database, at=moment, rates=_rates_in_bp(rates), client_code=client_code)
    report_table(
        ctx,
        result["buckets"],
        ("bucket", "outstanding_cents", "rate_bp", "provision_cents"),
        target=target,
        empty="nothing owed on that date",
        footer=lambda _rows: (
            f"\nprovision {result['provision_cents']} cents"
            f" against {result['outstanding_cents']} cents owed"
        ),
    )


def _split_rates(rates: tuple[str, ...]) -> list[tuple[str, str]]:
    """Split BUCKET:PERCENT arguments, refusing one that is not shaped like one."""
    pairs: list[tuple[str, str]] = []
    for rate in rates:
        bucket, separator, percent = rate.partition(":")
        if not separator or not bucket or not percent:
            raise InputError("a rate is written BUCKET:PERCENT", value=rate)
        pairs.append((bucket.strip(), percent.strip()))
    return pairs


def _percent_to_bp(percent: str) -> int:
    """A percentage written as a decimal, in basis points."""
    try:
        value = Decimal(percent)
    except InvalidOperation as exc:
        raise InputError("a provision rate is a number", value=percent) from exc
    if value < 0 or value > 100:
        raise InputError("a provision rate is between 0 and 100", value=percent)
    return int((value * 100).to_integral_value())


@click.command("provision-movement")
@click.option("--from", "since", required=True, help="The first day, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="The last day, YYYY-MM-DD.")
@click.option(
    "--rate",
    "rates",
    multiple=True,
    help="A bucket's rate as BUCKET:PERCENT, e.g. 90+:75. Repeatable.",
)
@out_option("Write the buckets here as a delimited file.")
@command_scope(write=False)
def report_provision_movement(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    rates: tuple[str, ...],
    target: Path | None,
) -> None:
    """What the provision was, what it is, and which bucket moved it."""
    result = provision_movement(database, since=since, until=until, rates=_rates_in_bp(rates))
    total = (
        f"\nprovision {result['opening_cents']} to {result['closing_cents']} cents,"
        f" a movement of {result['movement_cents']}"
    )
    report_table(
        ctx,
        result["buckets"],
        ("bucket", "opening_cents", "closing_cents", "movement_cents"),
        target=target,
        empty="nothing owed on either date",
        footer=lambda _rows: total,
    )


def _rates_in_bp(rates: tuple[str, ...]) -> dict[str, int]:
    """The bucket rates given on the command line, in basis points."""
    return {bucket: _percent_to_bp(value) for bucket, value in _split_rates(rates)}
