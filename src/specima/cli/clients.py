"""Client account commands: create, list and show, and the people to ring at each one."""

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
from specima.money import parse_cents
from specima.store.client_contacts import ClientContactRepository
from specima.store.client_timeline import client_timeline
from specima.store.clients import ClientRepository, redate_open_invoices
from specima.store.credit_limit import headroom
from specima.store.db import Database


@click.group()
def client() -> None:
    """Clients who send samples."""


@client.command("add")
@click.option("--code", required=True, help="Short account code, e.g. NW-1.")
@click.option("--name", required=True, help="Registered name of the organisation.")
@click.option("--email", default=None, help="Billing contact email.")
@click.option("--phone", default=None, help="Billing contact phone.")
@click.option("--tax-bp", default=0, show_default=True, help="Tax rate in basis points.")
@click.option("--terms", default=30, show_default=True, help="Payment terms in days.")
@command_scope(write=True)
def client_add(
    ctx: click.Context,
    database: Database,
    code: str,
    name: str,
    email: str | None,
    phone: str | None,
    tax_bp: int,
    terms: int,
) -> None:
    """Create a client account."""
    created = ClientRepository(database).create(
        actor=ctx.obj["actor"],
        code=code,
        name=name,
        contact_email=email,
        contact_phone=phone,
        tax_rate_bp=tax_bp,
        payment_terms_days=terms,
    )
    text = pair_lines(
        [
            ("id", created.id),
            ("code", created.code),
            ("name", created.name),
            ("status", created.status),
        ]
    )
    emit_for(ctx, created.as_dict(), text=text)


@client.command("list")
@click.option("--status", default=None, help="Only clients in this status.")
@command_scope(write=False)
def client_list(ctx: click.Context, database: Database, status: str | None) -> None:
    """List client accounts."""
    clients = ClientRepository(database).list(status=status)
    rows = [
        {"code": item.code, "name": item.name, "status": item.status, "id": item.id}
        for item in clients
    ]
    emit_for(
        ctx,
        [item.as_dict() for item in clients],
        text=table(rows, ["code", "name", "status", "id"]),
    )


@client.command("show")
@click.argument("code")
@command_scope(write=False)
def client_show(ctx: click.Context, database: Database, code: str) -> None:
    """Show one client by account code."""
    found = require_found(
        ClientRepository(database).by_code_or_fail(code),
        "no such client",
        code=code,
    )
    text = pair_lines(
        [
            ("id", found.id),
            ("code", found.code),
            ("name", found.name),
            ("email", found.contact_email),
            ("phone", found.contact_phone),
            ("tax rate", f"{found.tax_rate_bp} bp"),
            ("terms", f"{found.payment_terms_days} days"),
            (
                "credit limit",
                "none" if found.credit_limit_cents is None else f"{found.credit_limit_cents} cents",
            ),
            ("status", found.status),
        ]
    )
    emit_for(ctx, found.as_dict(), text=text)


@client.command("status")
@click.argument("code")
@click.option(
    "--set",
    "status",
    required=True,
    type=click.Choice(["active", "on_hold", "closed"]),
    help="The status the account moves to.",
)
@command_scope(write=True)
def client_status(ctx: click.Context, database: Database, code: str, status: str) -> None:
    """Put an account on hold, close it, or bring it back to active.

    A status is not a label: `on_hold` stops new work reaching the bench (a credit
    stop), and `closed` stops new work and new documents. What is already under way
    is still invoiced, which is the whole point of putting an account on hold
    rather than deleting it.
    """
    client = ClientRepository(database).by_code_or_fail(code)
    with database.transaction():
        updated = ClientRepository(database).set_status(
            actor=ctx.obj["actor"], client_id=client.id, status=status
        )
    emit_record(ctx, updated, "code", "name", "status")


@client.command("credit-limit")
@click.argument("code")
@click.option("--amount", default=None, help="What the account may owe, e.g. 25000.00.")
@click.option("--clear", "clear_limit", is_flag=True, help="Remove the ceiling.")
@command_scope(write=True)
def client_credit_limit(
    ctx: click.Context, database: Database, code: str, amount: str | None, clear_limit: bool
) -> None:
    """Put a ceiling on what an account may owe, or take it away.

    The ceiling is checked when an invoice is issued: the invoice is refused when the
    account's exposure - what its invoices owe, less the money the ledger holds - plus
    this invoice would go past the limit. Zero is a real ceiling and stops the next
    invoice; `--clear` removes it so the account is not capped at all.
    """
    if clear_limit == (amount is not None):
        raise click.UsageError("give one of --amount or --clear")
    cents = None if clear_limit else parse_cents(amount or "")
    with database.transaction():
        updated = ClientRepository(database).set_credit_limit(
            actor=ctx.obj["actor"], code=code, cents=cents
        )
    emit_record(ctx, updated, "code", "name", "credit_limit_cents")


@client.command("update")
@click.argument("code")
@click.option("--name", default=None, help="Registered name of the organisation.")
@click.option("--email", default=None, help="Billing contact email.")
@click.option("--phone", default=None, help="Billing contact phone.")
@click.option("--tax-bp", default=None, type=int, help="Tax rate in basis points.")
@click.option("--terms", default=None, type=int, help="Payment terms in days.")
@command_scope(write=True)
def client_update(
    ctx: click.Context,
    database: Database,
    code: str,
    name: str | None,
    email: str | None,
    phone: str | None,
    tax_bp: int | None,
    terms: int | None,
) -> None:
    """Change a client's details; the code itself is not editable."""
    updated = ClientRepository(database).update(
        actor=ctx.obj["actor"],
        code=code,
        name=name,
        contact_email=email,
        contact_phone=phone,
        tax_rate_bp=tax_bp,
        payment_terms_days=terms,
    )
    emit_record(ctx, updated, "code", "name", "contact_email", "tax_rate_bp", "payment_terms_days")


@client.command("credit-check")
@click.argument("code")
@click.option("--amount", required=True, help="What the invoice would be, e.g. 4200.00.")
@click.option("--at", "moment", default=None, help="The day to read the account on, YYYY-MM-DD.")
@command_scope(write=False)
def client_credit_check(
    ctx: click.Context, database: Database, code: str, amount: str, moment: str | None
) -> None:
    """Say whether an invoice of this size would pass the account's ceiling."""
    room = headroom(database, client_code=code, at=moment)
    cents = parse_cents(amount)
    limit = room["credit_limit_cents"]
    over_by = 0 if limit is None else max(cents - int(room["headroom_cents"] or 0), 0)
    verdict = "no ceiling" if limit is None else ("passes" if over_by == 0 else "over the ceiling")
    payload = {**room, "invoice_cents": cents, "over_by_cents": over_by, "verdict": verdict}
    text = pair_lines(
        [
            ("client", room["client"]),
            ("at", room["at"]),
            ("credit limit", "none" if limit is None else f"{limit} cents"),
            ("exposure", f"{room['exposure_cents']} cents"),
            ("headroom", "unlimited" if limit is None else f"{room['headroom_cents']} cents"),
            ("invoice", f"{cents} cents"),
            ("verdict", verdict if over_by == 0 else f"{verdict} by {over_by} cents"),
        ]
    )
    emit_for(ctx, payload, text=text)


@client.command("terms")
@click.argument("code")
@click.option("--days", required=True, type=int, help="Payment terms in days.")
@click.option(
    "--redate",
    "redate",
    is_flag=True,
    help="Move the due date of the client's open invoices to the new terms.",
)
@command_scope(write=True)
def client_terms(
    ctx: click.Context, database: Database, code: str, days: int, redate: bool
) -> None:
    """Change a client's payment terms, and optionally re-date the invoices already out."""
    with database.transaction():
        updated = ClientRepository(database).update(
            actor=ctx.obj["actor"], code=code, payment_terms_days=days
        )
        moved = (
            redate_open_invoices(
                database, actor=ctx.obj["actor"], client_id=updated.id, terms_days=days
            )
            if redate
            else []
        )
    text = pair_lines([("code", updated.code), ("terms", f"{updated.payment_terms_days} days")])
    if redate:
        text += f"\n{moved.__len__()} open invoices moved to the new terms"
    emit_for(ctx, {"client": updated.as_dict(), "moved": moved}, text=text)


@client.command("contact-add")
@click.argument("code")
@click.option("--name", required=True, help="Who to ask for.")
@click.option("--role", default=None, help="What they do there, e.g. reception.")
@click.option("--email", default=None, help="Their email.")
@click.option("--phone", default=None, help="Their phone.")
@click.option("--primary", is_flag=True, help="Ring this one first.")
@command_scope(write=True)
def client_contact_add(
    ctx: click.Context,
    database: Database,
    code: str,
    name: str,
    role: str | None,
    email: str | None,
    phone: str | None,
    primary: bool,
) -> None:
    """Add one person to a client account.

    The account's billing email is the address for an invoice, not the person to call when a
    sample arrives unsealed. The first contact added becomes the one to ring first, because a
    list with nobody at the top is a list nobody uses.
    """
    added = ClientContactRepository(database).add(
        actor=ctx.obj["actor"],
        code=code,
        name=name,
        role=role,
        email=email,
        phone=phone,
        primary=primary,
    )
    emit_for(
        ctx,
        added.as_dict(),
        text=pair_lines(
            [
                ("client", code),
                ("name", added.name),
                ("role", added.role),
                ("email", added.email),
                ("phone", added.phone),
                ("first call", "yes" if added.primary else "no"),
            ]
        ),
    )


CONTACT_COLUMNS = ("name", "role", "email", "phone", "first call")


@client.command("contact-list")
@click.argument("code")
@command_scope(write=False)
def client_contact_list(ctx: click.Context, database: Database, code: str) -> None:
    """List the people on one client account, the one to ring first at the top."""
    contacts = ClientContactRepository(database).list_for(code)
    rows = [
        {
            "name": contact.name,
            "role": contact.role,
            "email": contact.email,
            "phone": contact.phone,
            "first call": "yes" if contact.primary else "no",
        }
        for contact in contacts
    ]
    emit_for(
        ctx, [contact.as_dict() for contact in contacts], text=table(rows, list(CONTACT_COLUMNS))
    )


@client.command("contact-primary")
@click.argument("code")
@click.option("--name", required=True, help="The contact to ring first.")
@command_scope(write=True)
def client_contact_primary(ctx: click.Context, database: Database, code: str, name: str) -> None:
    """Move the first-call mark to another contact of the same account."""
    promoted = ClientContactRepository(database).make_primary(
        actor=ctx.obj["actor"], code=code, name=name
    )
    emit_record(ctx, promoted, "name", "role", "email", "phone", "primary_flag")


@client.command("contact-remove")
@click.argument("code")
@click.option("--name", required=True, help="The contact to remove.")
@command_scope(write=True)
def client_contact_remove(ctx: click.Context, database: Database, code: str, name: str) -> None:
    """Remove one contact; the account keeps the rest."""
    ClientContactRepository(database).remove(actor=ctx.obj["actor"], code=code, name=name)
    click.echo(f"removed {name} from {code}")


TIMELINE_COLUMNS = ("at", "kind", "what", "detail")


@client.command("timeline")
@click.argument("code")
@out_option("Write the events here as a delimited file for the account file.")
@command_scope(write=False)
def client_timeline_command(
    ctx: click.Context, database: Database, code: str, target: Path | None
) -> None:
    """Everything that happened on one account, oldest first."""
    rows = client_timeline(database, code=code)
    emit_table(ctx, rows, TIMELINE_COLUMNS, target=target, empty="nothing happened on this account")
