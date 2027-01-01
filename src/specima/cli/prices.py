"""Price-list commands: the prices a client has actually agreed to."""

from __future__ import annotations

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import command_scope, emit_table
from specima.domain.pricing import RUSH_HELP
from specima.errors import InputError
from specima.money import parse_cents
from specima.store.catalog import CatalogRepository
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.prices import PriceRepository

PRICE_COLUMNS = [
    "list_name",
    "effective_from",
    "effective_to",
    "method_code",
    "analyte_code",
    "price_cents",
    "rush_surcharge_bp",
]


@click.group()
def price() -> None:
    """Negotiated prices: what one client pays for one test."""


@price.command("set")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--name", "list_name", required=True, help="Name of the agreement, e.g. 2026 rates.")
@click.option("--from", "effective_from", required=True, help="First day in force, YYYY-MM-DD.")
@click.option("--to", "effective_to", default=None, help="Last day in force, YYYY-MM-DD.")
@click.option("--method", "method_code", required=True, help="Method code, e.g. IC-NO3.")
@click.option("--analyte", "analyte_code", required=True, help="Analyte code, e.g. NO3.")
@click.option("--amount", required=True, help="Negotiated price, e.g. 18.00.")
@click.option("--rush-bp", default=0, show_default=True, type=str, help=RUSH_HELP)
@command_scope(write=True)
def price_set(
    ctx: click.Context,
    database: Database,
    client_code: str,
    list_name: str,
    effective_from: str,
    effective_to: str | None,
    method_code: str,
    analyte_code: str,
    amount: str,
    rush_bp: str,
) -> None:
    """Put one negotiated price in force for a client."""
    try:
        surcharge = int(rush_bp)
    except ValueError as exc:
        raise InputError(RUSH_HELP, bp=rush_bp) from exc
    client = ClientRepository(database).by_code_or_fail(client_code)
    method_analyte_id = CatalogRepository(database).method_analyte_id(
        method_code.strip().upper(), analyte_code.strip().upper()
    )
    with database.transaction():
        stored = PriceRepository(database).set_price(
            actor=ctx.obj["actor"],
            client_id=client.id,
            list_name=list_name,
            effective_from=effective_from,
            effective_to=effective_to,
            method_analyte_id=method_analyte_id,
            price_cents=parse_cents(amount),
            rush_surcharge_bp=surcharge,
        )
        warning = PriceRepository(database).overlap_warning(
            client_id=client.id, method_analyte_id=method_analyte_id, price=stored
        )
    payload = stored.as_dict()
    fields = ("client_code", "list_name", "effective_from", "price_cents", "rush_surcharge_bp")
    text = pair_lines([(field.replace("_", " "), payload[field]) for field in fields])
    if warning:
        payload["warning"] = warning
        text += "\n" + warning
    emit_for(ctx, payload, text=text)


@price.command("list")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@command_scope(write=False)
def price_list(ctx: click.Context, database: Database, client_code: str) -> None:
    """Show the prices this client has agreed to."""
    client = ClientRepository(database).by_code_or_fail(client_code)
    rows = PriceRepository(database).prices(client_id=client.id)
    emit_table(
        ctx,
        [entry.as_dict() for entry in rows],
        PRICE_COLUMNS,
        empty="no negotiated prices for this client",
    )


@price.command("copy")
@click.option("--from-client", "from_code", required=True, help="Account code to copy from.")
@click.option("--to-client", "to_code", required=True, help="Account code to copy to.")
@click.option("--name", "list_name", required=True, help="Name of the new agreement.")
@click.option("--from", "effective_from", required=True, help="First day in force, YYYY-MM-DD.")
@click.option("--to", "effective_to", default=None, help="Last day in force, YYYY-MM-DD.")
@click.option(
    "--uplift-bp", default=0, show_default=True, help="Change each price by this many basis points."
)
@command_scope(write=True)
def price_copy(
    ctx: click.Context,
    database: Database,
    from_code: str,
    to_code: str,
    list_name: str,
    effective_from: str,
    effective_to: str | None,
    uplift_bp: int,
) -> None:
    """Copy one client's agreed prices onto another, including rush basis points (5000 is 50%).

    The optional uplift changes only the base prices.
    """
    repository = ClientRepository(database)
    source = repository.by_code_or_fail(from_code)
    target = repository.by_code_or_fail(to_code)
    copied = PriceRepository(database).copy_prices(
        actor=ctx.obj["actor"],
        from_client_id=source.id,
        to_client_id=target.id,
        list_name=list_name,
        effective_from=effective_from,
        effective_to=effective_to,
        uplift_bp=uplift_bp,
    )
    emit_table(ctx, [entry.as_dict() for entry in copied], PRICE_COLUMNS)
