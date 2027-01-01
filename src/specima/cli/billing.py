"""Invoice commands: building, issuing, crediting, showing and exporting.

Payments have their own module (`cli/payments.py`): they are a separate family of
commands over a separate store module, and a file that answers for both grows past
what a reader can hold.
"""

from pathlib import Path

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import (
    command_scope,
    database_scope,
    emit_record,
    emit_table,
    handle_errors,
    out_option,
    require_found,
    split_period,
    with_json,
)
from specima.store.billing import BillingRepository
from specima.store.clients import ClientRepository
from specima.store.corrections import correct
from specima.store.db import Database
from specima.store.files import INVOICE_COLUMNS, as_csv, invoice_rows
from specima.store.payment_ledger import payments_for_invoice
from specima.store.reasons import last_reason

PAYMENT_COLUMNS = (
    "id",
    "client",
    "status",
    "method",
    "received_on",
    "reference",
    "amount_cents",
    "allocated_cents",
    "unapplied_cents",
)


@click.group()
def invoice() -> None:
    """Invoices built from released work."""


@invoice.command("build")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--period", required=True, help="Billing period as START..END (YYYY-MM-DD).")
@click.option("--issue-date", required=True, help="Issue date, YYYY-MM-DD.")
@click.pass_context
@with_json
@handle_errors
def invoice_build(ctx: click.Context, client_code: str, period: str, issue_date: str) -> None:
    """Draft an invoice for the released tests in a period."""
    start, end = split_period(period)
    with database_scope(ctx) as database:
        client = require_found(
            ClientRepository(database).by_code_or_fail(client_code),
            "no such client",
            code=client_code,
        )
        with database.transaction():
            built = BillingRepository(database).build_invoice(
                actor=ctx.obj["actor"],
                client_id=client.id,
                period_start=start,
                period_end=end,
                issue_date=issue_date,
            )
    emit_record(ctx, built, "number", "status", "net_cents", "tax_cents", "total_cents")


@invoice.command("preview")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--period", required=True, help="Billing period as START..END (YYYY-MM-DD).")
@click.option("--issue-date", required=True, help="Issue date, YYYY-MM-DD.")
@command_scope(write=False)
def invoice_preview(
    ctx: click.Context, database: Database, client_code: str, period: str, issue_date: str
) -> None:
    """Show what an invoice would say, without writing it."""
    start, end = split_period(period)
    client = require_found(
        ClientRepository(database).by_code_or_fail(client_code),
        "no such client",
        code=client_code,
    )
    draft = BillingRepository(database).draft_invoice(
        client_id=client.id,
        period_start=start,
        period_end=end,
        issue_date=issue_date,
    )
    head = pair_lines(
        [
            ("client", f"{draft.client_code}  {draft.client_name}"),
            ("period", f"{draft.period_start} .. {draft.period_end}"),
            ("issue date", draft.issue_date),
            ("due date", draft.due_date),
            ("lines", len(draft.lines)),
            ("net cents", draft.net_cents),
            ("tax cents", draft.tax_cents),
            ("total cents", draft.total_cents),
        ]
    )
    detail = "\n".join(
        f"{draft.descriptions[test_id]}  {amount}" for test_id, amount in draft.lines
    )
    emit_for(ctx, draft.as_dict(), text=f"{head}\n{detail}")


@invoice.command("issue")
@click.argument("invoice_id")
@click.option("--on", "issued_on", default=None, help="The day the invoice was sent, YYYY-MM-DD.")
@command_scope(write=True)
def invoice_issue(
    ctx: click.Context, database: Database, invoice_id: str, issued_on: str | None
) -> None:
    """Issue a draft invoice."""
    issued = BillingRepository(database).issue_invoice(
        actor=ctx.obj["actor"], invoice_id=invoice_id, issued_on=issued_on
    )
    emit_record(ctx, issued, "number", "status", "due_date")


@invoice.command("credit")
@click.argument("invoice_id")
@click.option("--amount", required=True, help="Net with --line, otherwise tax inclusive.")
@click.option("--reason", required=True, help="Why the credit was issued.")
@click.option("--issued-on", required=True, help="Date the credit note was issued.")
@click.option(
    "--line",
    "line_position",
    default=None,
    type=int,
    help="Position of the invoice line this credit reverses.",
)
@command_scope(write=True)
def invoice_credit(
    ctx: click.Context,
    database: Database,
    invoice_id: str,
    amount: str,
    reason: str,
    issued_on: str,
    line_position: int | None,
) -> None:
    """Credit part of an open invoice back to the client, or one line of it."""
    credited = BillingRepository(database).credit_note(
        actor=ctx.obj["actor"],
        invoice_id=invoice_id,
        amount=amount,
        reason=reason,
        issued_on=issued_on,
        line_position=line_position,
    )
    emit_record(
        ctx, credited, "number", "status", "total_cents", "credited_cents", "outstanding_cents"
    )


@invoice.command("show")
@click.argument("invoice_id")
@command_scope(write=False)
def invoice_show(ctx: click.Context, database: Database, invoice_id: str) -> None:
    """Show one invoice, and why it was voided when it was.

    A voided invoice keeps its number and its totals, so the row alone says nothing about what
    went wrong. The reason is on the audit entry the void wrote; it is printed here rather than
    left in the log for whoever thinks to go looking.
    """
    found = BillingRepository(database).get_invoice(invoice_id)
    lines = [
        ("number", found.number),
        ("status", found.status),
        ("total", f"{found.total_cents} cents"),
        ("paid", f"{found.paid_cents} cents"),
        ("credited", f"{found.credited_cents} cents"),
        ("outstanding", f"{found.outstanding_cents} cents"),
    ]
    if found.status == "void":
        reason = last_reason(database, action="invoice.void", entity_id=found.id)
        lines.append(("voided", reason or "no reason recorded"))
    payload = found.as_dict()
    changes = [
        dict(row)
        for row in database.query_all(
            """SELECT c.corrected_on,l.position,c.description,c.quantity,c.reason,
                  extra.number AS supplement
           FROM line_corrections c JOIN invoice_lines l ON l.id=c.line_id
           LEFT JOIN invoices extra ON extra.id=c.supplement_id
           WHERE l.invoice_id=? ORDER BY c.rowid""",
            (found.id,),
        )
    ]
    if changes:
        payload["corrections"] = changes
        for item in changes:
            lines.append(
                (
                    item["corrected_on"],
                    f"line {item['position']} "
                    f"{item['description']} x {item['quantity']} "
                    f"{item['supplement'] or ''}",
                )
            )
    emit_for(ctx, payload, text=pair_lines(lines))


@invoice.command("export")
@click.option("--client", "client_code", default=None, help="Only this client's invoices.")
@click.option("--since", default=None, help="Only invoices issued on or after this date.")
@click.option(
    "--to",
    "target",
    default=None,
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write the file here instead of printing it.",
)
@command_scope(write=False)
def invoice_export(
    _ctx: click.Context,
    database: Database,
    client_code: str | None,
    since: str | None,
    target: Path | None,
) -> None:
    """Export invoices as a delimited file, with the amounts in cents."""
    rows = invoice_rows(database, client_code=client_code, since=since)
    text = as_csv(rows, INVOICE_COLUMNS)
    if target is None:
        click.echo(text, nl=False)
        return
    target.write_text(text, encoding="utf-8")
    click.echo(f"wrote {len(rows)} rows to {target}")


@invoice.command("void")
@click.argument("invoice_id")
@click.option("--reason", required=True, help="Why the invoice does not stand.")
@command_scope(write=True)
def invoice_void(ctx: click.Context, database: Database, invoice_id: str, reason: str) -> None:
    """Void an unpaid invoice, keeping its number in the record."""
    voided = BillingRepository(database).void_invoice(
        actor=ctx.obj["actor"], invoice_id=invoice_id, reason=reason
    )
    emit_record(ctx, voided, "number", "status", "total_cents", "paid_cents", "credited_cents")


@invoice.command("payments")
@click.argument("invoice_id")
@command_scope(write=False)
def invoice_payments(ctx: click.Context, database: Database, invoice_id: str) -> None:
    """List the payments applied to one invoice, oldest first."""
    rows = payments_for_invoice(database, invoice_id=invoice_id)
    emit_table(
        ctx,
        rows,
        ("received_on", "reference", "method", "amount_cents"),
        empty="no payments applied to this invoice",
    )


@invoice.command("credits")
@click.argument("invoice_id")
@command_scope(write=False)
def invoice_credits(ctx: click.Context, database: Database, invoice_id: str) -> None:
    """List the credit notes issued against one invoice."""
    notes = BillingRepository(database).credit_notes(invoice_id)
    emit_table(
        ctx,
        notes,
        ("number", "issued_on", "amount_cents", "net_cents", "tax_cents", "reason"),
        empty="no credit notes on this invoice",
    )


@invoice.command("list")
@click.option("--client", "client_code", default=None, help="Only this client's invoices.")
@click.option(
    "--status",
    default=None,
    type=click.Choice(["draft", "issued", "part_paid", "paid", "void"]),
    help="Only invoices in this state.",
)
@click.option("--due-before", default=None, help="Only invoices due before this day, YYYY-MM-DD.")
@out_option("Write the list here as a delimited file.")
@command_scope(write=False)
def invoice_list(
    ctx: click.Context,
    database: Database,
    client_code: str | None,
    status: str | None,
    due_before: str | None,
    target: Path | None,
) -> None:
    """List sent bills. Use --status draft or --status void for other documents."""
    rows = BillingRepository(database).list_invoices(
        client_code=client_code, status=status, due_before=due_before
    )
    emit_table(
        ctx,
        rows,
        (
            "number",
            "client",
            "status",
            "issue_date",
            "due_date",
            "total_cents",
            "outstanding_cents",
        ),
        target=target,
        empty="no invoices match",
    )


@invoice.command("correct")
@click.argument("invoice_id")
@click.option("--line", "position", required=True, type=click.IntRange(min=1))
@click.option("--quantity", type=click.IntRange(min=0), help="New total quantity.")
@click.option("--description", help="Corrected wording.")
@click.option("--reason", required=True)
@command_scope(write=True)
def invoice_correct(
    ctx: click.Context,
    database: Database,
    invoice_id: str,
    position: int,
    quantity: int | None,
    description: str | None,
    reason: str,
) -> None:
    """Post only the difference at the original price, even when paid."""
    if quantity is None and description is None:
        raise click.UsageError("Give --quantity or --description.")
    result = correct(
        BillingRepository(database),
        actor=ctx.obj["actor"],
        invoice_id=invoice_id,
        position=position,
        quantity=quantity,
        description=description,
        reason=reason,
    )
    emit_for(ctx, result, text=pair_lines(list(result.items())))
