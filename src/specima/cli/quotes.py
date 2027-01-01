"""Quotation commands: priced offers to a client before any sample arrives."""

from __future__ import annotations

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import (
    command_scope,
    emit_record,
    emit_table,
    require_found,
)
from specima.errors import InputError
from specima.store.catalog import CatalogRepository
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.quote_explain import quote_explain
from specima.store.quotes import Quote, QuotedItem, QuoteRepository
from specima.store.samples import SampleRepository

QUOTE_COLUMNS = ["number", "status", "issue_date", "valid_until", "total_cents"]


def parse_item(text: str) -> QuotedItem:
    """Read one ``METHOD/ANALYTE[:QTY]`` argument into a quoted item."""
    body, _, quantity_text = text.partition(":")
    method_code, _, analyte_code = body.partition("/")
    if not method_code or not analyte_code:
        raise InputError("a quote item is written METHOD/ANALYTE[:QTY]", value=text)
    quantity = 1
    if quantity_text:
        try:
            quantity = int(quantity_text)
        except ValueError as exc:
            raise InputError("a quote quantity must be a whole number", value=text) from exc
    return QuotedItem(method_analyte_id=f"{method_code}/{analyte_code}", quantity=quantity)


@click.group()
def quote() -> None:
    """Priced offers to a client, before any work is ordered."""


@quote.command("create")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--issue-date", required=True, help="Date the offer is made, YYYY-MM-DD.")
@click.option("--valid-until", required=True, help="Last day the offer stands, YYYY-MM-DD.")
@click.option(
    "--item",
    "items",
    multiple=True,
    required=True,
    help="One quoted test as METHOD/ANALYTE[:QTY]; repeat for more.",
)
@command_scope(write=True)
def quote_create(
    ctx: click.Context,
    database: Database,
    client_code: str,
    issue_date: str,
    valid_until: str,
    items: tuple[str, ...],
) -> None:
    """Price a basket of tests for a client and record it as a draft."""
    client = require_found(
        ClientRepository(database).by_code_or_fail(client_code),
        "no such client",
        code=client_code,
    )
    catalog = CatalogRepository(database)
    wanted = []
    for text in items:
        item = parse_item(text)
        method_code, _, analyte_code = item.method_analyte_id.partition("/")
        wanted.append(
            QuotedItem(
                method_analyte_id=catalog.method_analyte_id(method_code, analyte_code),
                quantity=item.quantity,
            )
        )
    with database.transaction():
        created = QuoteRepository(database).create_quote(
            actor=ctx.obj["actor"],
            client_id=client.id,
            issue_date=issue_date,
            valid_until=valid_until,
            items=wanted,
        )
    emit_record(
        ctx, created, "number", "status", "valid_until", "net_cents", "tax_cents", "total_cents"
    )


@quote.command("show")
@click.argument("quote_id")
@command_scope(write=False)
def quote_show(ctx: click.Context, database: Database, quote_id: str) -> None:
    """Show a quote, its total and the ordered and remaining quantities per line."""
    found = QuoteRepository(database).get_quote(quote_id)
    head = pair_lines(
        [
            ("number", found.number),
            ("client", f"{found.client_code}  {found.client_name}"),
            ("status", found.status),
            ("issue date", found.issue_date),
            ("valid until", found.valid_until),
            ("net cents", found.net_cents),
            ("tax cents", found.tax_cents),
            ("total cents", found.total_cents),
        ]
    )
    detail = "\n".join(
        f"{line.description}  {line.quantity} x {line.unit_price_cents} = {line.amount_cents}"
        f"  ({line.ordered} ordered, {line.remaining} remaining)"
        for line in found.lines
    )
    emit_for(ctx, found.as_dict(), text=f"{head}\n{detail}")


@quote.command("list")
@click.option("--client", "client_code", default=None, help="Only this client's quotes.")
@command_scope(write=False)
def quote_list(ctx: click.Context, database: Database, client_code: str | None) -> None:
    """List quotes, newest first."""
    client_id = None
    if client_code is not None:
        client_id = require_found(
            ClientRepository(database).by_code_or_fail(client_code),
            "no such client",
            code=client_code,
        ).id
    rows = QuoteRepository(database).quotes(client_id=client_id)
    emit_table(
        ctx,
        [_row(entry) for entry in rows],
        QUOTE_COLUMNS,
        empty="no quotes",
    )


@quote.command("order")
@click.argument("quote_id")
@click.option("--sample", "sample_code", required=True, help="Code of the sample to test.")
@command_scope(write=True)
def quote_order(ctx: click.Context, database: Database, quote_id: str, sample_code: str) -> None:
    """Order one of each remaining test on a new sample at the quoted prices."""
    sample = require_found(
        SampleRepository(database).by_code(sample_code.strip().upper()),
        "no such sample",
        code=sample_code,
    )
    with database.transaction():
        ordered = QuoteRepository(database).order_quote(
            actor=ctx.obj["actor"], quote_id=quote_id, sample_id=sample.id
        )
    emit_for(
        ctx,
        {"quote_id": quote_id, "sample": sample.code, "tests": ordered},
        text=pair_lines([("sample", sample.code), ("tests", len(ordered))]),
    )


@quote.command("send")
@click.argument("quote_id")
@command_scope(write=True)
def quote_send(ctx: click.Context, database: Database, quote_id: str) -> None:
    """Mark a draft quote as sent to the client."""
    moved = QuoteRepository(database).send_quote(actor=ctx.obj["actor"], quote_id=quote_id)
    emit_record(ctx, moved, "number", "status", "valid_until", "total_cents")


@quote.command("accept")
@click.argument("quote_id")
@command_scope(write=True)
def quote_accept(ctx: click.Context, database: Database, quote_id: str) -> None:
    """Record that the client accepted a sent quote."""
    moved = QuoteRepository(database).accept_quote(actor=ctx.obj["actor"], quote_id=quote_id)
    emit_record(ctx, moved, "number", "status", "total_cents")


@quote.command("decline")
@click.argument("quote_id")
@click.option("--reason", default=None, help="Why the client turned it down.")
@command_scope(write=True)
def quote_decline(
    ctx: click.Context, database: Database, quote_id: str, reason: str | None
) -> None:
    """Record that the client declined a sent quote."""
    moved = QuoteRepository(database).decline_quote(
        actor=ctx.obj["actor"], quote_id=quote_id, reason=reason
    )
    emit_record(ctx, moved, "number", "status", "total_cents")


@quote.command("expire")
@click.option("--as-of", required=True, help="Close quotes whose window ended before this day.")
@command_scope(write=True)
def quote_expire(ctx: click.Context, database: Database, as_of: str) -> None:
    """Close every sent quote whose validity window has ended."""
    with database.transaction():
        closed = QuoteRepository(database).expire_quotes(actor=ctx.obj["actor"], as_of=as_of)
    emit_table(
        ctx,
        [_row(entry) for entry in closed],
        QUOTE_COLUMNS,
        empty="no quote had run out",
    )


def _row(entry: Quote) -> dict[str, object]:
    return {
        "number": entry.number,
        "status": entry.status,
        "issue_date": entry.issue_date,
        "valid_until": entry.valid_until,
        "total_cents": entry.total_cents,
    }


LINE_COLUMNS = ("position", "method", "analyte", "quantity", "unit_price_cents", "amount_cents")
INVOICE_COLUMNS = ("number", "status", "issue_date", "total_cents")


@quote.command("explain")
@click.argument("number")
@command_scope(write=False)
def quote_explain_command(ctx: click.Context, database: Database, number: str) -> None:
    """Why one quote costs what it costs, and which invoice carried it."""
    answer = quote_explain(database, number=number)
    head = pair_lines(
        [
            ("quote", answer["number"]),
            ("client", f"{answer['client']} {answer['client_name']}"),
            ("status", answer["status"]),
            ("issued", answer["issue_date"]),
            ("valid until", answer["valid_until"]),
            ("net", f"{answer['net_cents']} cents"),
            ("tax", f"{answer['tax_cents']} cents at {answer['tax_rate_bp']} bp"),
            ("total", f"{answer['total_cents']} cents"),
        ]
    )
    text = "\n".join(
        [
            head,
            "",
            "quoted",
            table(answer["lines"], LINE_COLUMNS, empty="nothing was quoted"),
            "",
            "invoiced",
            table(answer["invoices"], INVOICE_COLUMNS, empty="no invoice yet"),
        ]
    )
    emit_for(ctx, answer, text=text)
