"""Billing a whole period at once: every account, one pass.

Its own module for the same reason the payment and report families have theirs: running the
month's billing is its own command over its own store module, and the invoice module is
already the longest one in the CLI.
"""

from pathlib import Path

import click

from specima.cli.render import emit_for, table
from specima.cli.support import command_scope, emit_table, out_option, split_period
from specima.store.billing import BillingRepository
from specima.store.bulk_billing import bill_period, preview_period
from specima.store.credit_notes import write_off_client
from specima.store.db import Database

BATCH_COLUMNS = (
    "client",
    "name",
    "invoice",
    "status",
    "lines",
    "net_cents",
    "tax_cents",
    "total_cents",
    "note",
)


@click.command("bill-all")
@click.option("--period", required=True, help="The billing period, START..END.")
@click.option("--issue-date", required=True, help="The day the invoices carry, YYYY-MM-DD.")
@click.option(
    "--draft-only", "draft_only", is_flag=True, help="Draft the invoices, do not issue them."
)
@click.option(
    "--dry-run", "dry_run", is_flag=True, help="Show what would be billed, writing nothing."
)
@out_option("Write the run here as a delimited file.")
@command_scope(write=True)
def invoice_bill_all(
    ctx: click.Context,
    database: Database,
    period: str,
    issue_date: str,
    draft_only: bool,
    dry_run: bool,
    target: Path | None,
) -> None:
    """Bill every active account for one period, in a single pass."""
    if draft_only and dry_run:
        raise click.UsageError("--draft-only and --dry-run cannot be combined")
    start, end = split_period(period)
    billing = BillingRepository(database)
    if dry_run:
        rows = preview_period(billing, period_start=start, period_end=end, issue_date=issue_date)
    else:
        rows = bill_period(
            billing,
            actor=ctx.obj["actor"],
            period_start=start,
            period_end=end,
            issue_date=issue_date,
            issue=not draft_only,
        )
    if target is not None:
        emit_table(ctx, rows, BATCH_COLUMNS, target=target, empty="nothing to bill")
        return
    text = table(rows, BATCH_COLUMNS, empty="nothing to bill in this period")
    if rows:
        billed = [row for row in rows if row["invoice"]]
        text += (
            f"\n{len(billed)} invoices for {sum(row['total_cents'] for row in billed)} cents"
            f", {len(rows) - len(billed)} accounts skipped"
        )
    emit_for(ctx, rows, text=text)


WRITE_OFF_COLUMNS = ("invoice", "outstanding_cents", "status", "note")


@click.command("write-off-all")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--reason", required=True, help="Why the debts are being given up.")
@click.option("--issued-on", required=True, help="The day the credit notes carry, YYYY-MM-DD.")
@click.option(
    "--dry-run", "dry_run", is_flag=True, help="Show what would be cleared, writing nothing."
)
@command_scope(write=True)
def invoice_write_off_all(
    ctx: click.Context,
    database: Database,
    client_code: str,
    reason: str,
    issued_on: str,
    dry_run: bool,
) -> None:
    """Write off every open invoice of one account, one credit note each."""
    rows = write_off_client(
        BillingRepository(database),
        actor=ctx.obj["actor"],
        client_code=client_code,
        reason=reason,
        issued_on=issued_on,
        dry_run=dry_run,
    )
    text = table(rows, WRITE_OFF_COLUMNS, empty="nothing open on this account")
    if rows:
        text += f"\n{sum(row['outstanding_cents'] for row in rows)} cents cleared"
    emit_for(ctx, rows, text=text)
