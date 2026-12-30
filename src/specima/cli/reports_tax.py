"""The tax report: what a laboratory owes for a period, rate by rate.

Its own module because it is its own question. The money reports answer what a client
owes; this one answers what the laboratory owes, and it is read by an accountant
filing a return rather than by a clerk chasing a payment.
"""

from pathlib import Path

import click

from specima.cli.render import emit_for, table
from specima.cli.support import (
    ReportSpec,
    command_scope,
    emit_table,
    out_option,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.db import Database
from specima.store.tax import tax_by_month, tax_by_quarter, vat_return
from specima.store.tax_by_client import tax_by_client
from specima.store.zero_rated import zero_rated

VAT_COLUMNS = (
    "tax_rate_bp",
    "invoices",
    "net_cents",
    "tax_cents",
    "credited_cents",
    "net_after_credits_cents",
    "tax_after_credits_cents",
)


@click.command("vat")
@click.option("--from", "since", required=True, help="First day of the period, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the period, YYYY-MM-DD.")
@out_option("Write the per-rate table here as a delimited file.")
@command_scope(write=False)
def report_vat(
    ctx: click.Context, database: Database, since: str, until: str, target: Path | None
) -> None:
    """Taxable base and tax per rate for a period, credits included."""
    payload = vat_return(database, since=since, until=until)
    if target is not None:
        emit_table(
            ctx, payload["rates"], VAT_COLUMNS, target=target, empty="nothing in this period"
        )
        return
    totals = payload["totals"]
    text = table(payload["rates"], VAT_COLUMNS, empty="nothing in this period")
    text += (
        f"\ntaxable base {totals['net_after_credits_cents']} cents"
        f" ; tax {totals['tax_after_credits_cents']} cents"
    )
    emit_for(ctx, payload, text=text)


_tax_month_total = summed_footer("tax_after_credits_cents", "cents of tax", "months")


TAX_TABLE_TAIL = (
    "invoices",
    "net_cents",
    "tax_cents",
    "credits",
    "credited_tax_cents",
    "tax_after_credits_cents",
)


report_tax_month = window_report(
    ReportSpec(
        "tax-month",
        without_client(tax_by_month),
        ("month", *TAX_TABLE_TAIL),
        "nothing was issued in this window",
        "The tax a return is filed for, month by month.",
        "Write the months here as a delimited file for the accountant.",
        footer=_tax_month_total,
    ),
    with_client=False,
)


report_tax_quarter = window_report(
    ReportSpec(
        "tax-quarter",
        without_client(tax_by_quarter),
        ("quarter", *TAX_TABLE_TAIL),
        "nothing was issued in this window",
        "The tax a return is filed for, quarter by quarter.",
        "Write the quarters here as a delimited file for the accountant.",
        footer=summed_footer("tax_after_credits_cents", "cents of tax", "quarters"),
    ),
    with_client=False,
)


TAX_CLIENT_COLUMNS = (
    "client",
    "name",
    "quarter",
    "invoices",
    "taxable_cents",
    "tax_cents",
    "effective_bp",
)

report_tax_by_client = window_report(
    ReportSpec(
        "tax-by-client",
        tax_by_client,
        TAX_CLIENT_COLUMNS,
        "no invoice was issued in this window",
        "The tax charged to each account, quarter by quarter, and the rate it came out at.",
        "Write the per-client tax here as a delimited file.",
        client_help="Only this client's tax.",
    )
)


ZERO_COLUMNS = (
    "client",
    "name",
    "client_rate_bp",
    "invoices",
    "invoiced_cents",
    "zero_rated_cents",
    "taxed_cents",
    "zero_rated_bp",
)

report_zero_rated = window_report(
    ReportSpec(
        "zero-rated",
        zero_rated,
        ZERO_COLUMNS,
        "no invoice was issued in this window",
        "What each account was billed with no tax on it, largest exposure first.",
        "Write the accounts here as a delimited file.",
        client_help="Only this client's invoices.",
    )
)
