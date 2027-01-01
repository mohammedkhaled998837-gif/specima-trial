"""The Specima command line.

Every command does the same three things: parse, call one repository or domain
function inside a transaction, format. Failures leave through one handler that
maps a :class:`~specima.errors.HireboundError` to its documented exit status, so
a script can tell "the answer is no" (exit 1) from "your input is unusable"
(exit 2).
"""

import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import click

from specima import __version__
from specima.cli.bench import test
from specima.cli.billing import invoice
from specima.cli.catalog import catalog
from specima.cli.clients import client
from specima.cli.compliance import site
from specima.cli.db import db, doctor
from specima.cli.instruments import instrument
from specima.cli.invoice_batch import invoice_bill_all, invoice_write_off_all
from specima.cli.invoice_charges import (
    invoice_add_line,
    invoice_late_fee,
    invoice_remove_line,
)
from specima.cli.invoice_chase import invoice_remind_all
from specima.cli.invoice_discount import invoice_discount
from specima.cli.invoice_explain import invoice_explain_command
from specima.cli.invoice_lines import invoice_lines
from specima.cli.invoice_plans import (
    invoice_plan,
    invoice_plan_change,
    invoice_plan_record,
    invoice_plan_release,
    invoice_plans,
    report_plan_book,
    report_plan_history,
    report_plan_schedule,
    report_plan_shortfall,
)
from specima.cli.invoice_reissue import invoice_reissue
from specima.cli.invoice_reminders import invoice_remind, invoice_reminders
from specima.cli.invoice_write_off import invoice_write_off
from specima.cli.metrics import metrics
from specima.cli.payments import payment
from specima.cli.payments_reconcile import payment_reconcile, payment_reconcile_all
from specima.cli.payments_unapply import (
    payment_apply_all,
    payment_apply_credit,
    payment_split,
    payment_unapply,
)
from specima.cli.prices import price
from specima.cli.quote_billing import quote_invoice
from specima.cli.quotes import quote
from specima.cli.reports import report
from specima.cli.reports_audit import report_audit_money
from specima.cli.reports_bench import (
    report_aliquot_gap,
    report_analyst_mix,
    report_analyte_mix,
    report_chain_dwell,
    report_client_cancel,
    report_client_matrix,
    report_client_price_drift,
    report_client_turnaround_drift,
    report_courier_lag,
    report_credit_method,
    report_custody_gaps,
    report_dilution_limit,
    report_due,
    report_due_weekday,
    report_hold_clash,
    report_hold_usage,
    report_instrument_qc,
    report_intake_condition,
    report_intake_weekday,
    report_matrix_mix,
    report_method_drift,
    report_method_readiness,
    report_outage_clash,
    report_permit_limits,
    report_price_drift,
    report_qc_chart,
    report_qc_expired,
    report_qc_loss,
    report_qc_material_life,
    report_qc_warn_streak,
    report_qualifier_mix,
    report_receipt_weekday,
    report_run_size,
    report_run_verdicts,
    report_rush_method,
    report_stale_drafts,
    report_unguarded_runs,
    report_verification_lag,
)
from specima.cli.reports_capacity import report_bench_capacity, report_instrument_load
from specima.cli.reports_cashbook import report_cashbook
from specima.cli.reports_cashflow import report_cashflow
from specima.cli.reports_clients import (
    report_client_growth,
    report_client_lifetime,
    report_client_price,
    report_contact_coverage,
    report_effort_share,
    report_price_index,
    report_site_effort,
    report_site_revenue,
    report_stopped_clients,
)
from specima.cli.reports_collections import (
    report_chase,
    report_chase_effect,
    report_late_fees,
    report_ledger,
    report_reminders,
    report_settlement_days,
    report_statement,
)
from specima.cli.reports_compliance import (
    report_compliance,
    report_sites,
    report_trend,
)
from specima.cli.reports_concentration import report_client_concentration
from specima.cli.reports_credit_reasons import report_credit_reasons
from specima.cli.reports_credit_usage import report_credit_usage
from specima.cli.reports_credits import (
    report_credit_cover,
    report_credit_note_age,
    report_credit_pace,
    report_credit_share,
    report_credits,
)
from specima.cli.reports_deposit import report_deposit_slip
from specima.cli.reports_downtime import report_downtime_pace, report_instrument_downtime
from specima.cli.reports_dso import (
    report_dso,
    report_dso_month,
    report_dso_over_terms,
    report_dso_pace,
)
from specima.cli.reports_exposure import report_exposure
from specima.cli.reports_forecast import report_forecast
from specima.cli.reports_holds import (
    report_extension_reasons,
    report_hold_extensions,
    report_hold_trend,
    report_hold_value,
)
from specima.cli.reports_intake import (
    report_aliquot_usage,
    report_cancel_reasons,
    report_container_mix,
    report_receipt_lag,
    report_rejection_pace,
    report_rejection_reasons,
    report_rejection_value,
    report_rejections,
    report_requeue_reasons,
    report_rework_methods,
    report_site_intake,
)
from specima.cli.reports_lag import (
    report_billing_lag,
    report_void_invoices,
    report_void_reasons,
)
from specima.cli.reports_maintenance import (
    report_instrument_cost,
    report_instrument_cost_pace,
    report_instrument_dependency,
    report_instrument_idle,
    report_instrument_payback,
    report_instrument_revenue,
    report_maintenance,
)
from specima.cli.reports_method_volume import report_method_volume
from specima.cli.reports_mix import (
    report_bench_value,
    report_revenue_by_kind,
    report_revenue_method,
    report_rush_pace,
    report_rush_revenue,
    report_rush_share,
)
from specima.cli.reports_money import (
    report_aging,
    report_client_balance,
    report_client_credit,
    report_credit_age,
    report_credit_headroom,
    report_invoice_fate,
    report_invoice_size,
    report_late_fee_candidates,
    report_movements,
    report_part_payments,
    report_price_gap,
    report_receivable_trend,
    report_receivables,
    report_revenue,
    report_revenue_month,
    report_revenue_quarter,
    report_unapplied_by_client,
    report_unbilled,
    report_unbilled_age,
    report_unbilled_method,
    report_unbilled_trend,
    report_writeoff_candidates,
)
from specima.cli.reports_provision import report_provision, report_provision_movement
from specima.cli.reports_quote_expiry import report_quote_expiry, report_quote_lapsed
from specima.cli.reports_quotes import (
    report_quote_concession,
    report_quote_conversion,
    report_quote_funnel,
    report_quote_invoice_lag,
    report_quote_price_gap,
    report_quote_response,
)
from specima.cli.reports_receipts import (
    report_card_share_pace,
    report_collection_rate,
    report_payment_mix,
    report_receipts,
    report_receipts_month,
    report_receipts_pace,
)
from specima.cli.reports_refunds import report_refund_share, report_refunds
from specima.cli.reports_retention import (
    report_retention,
    report_retention_summary,
    report_store_load,
)
from specima.cli.reports_tax import (
    report_tax_by_client,
    report_tax_month,
    report_tax_quarter,
    report_vat,
    report_zero_rated,
)
from specima.cli.reports_unapplied import report_application_lag, report_unapplied_age
from specima.cli.reports_volume import (
    report_amendment_methods,
    report_amendments,
    report_sample_value,
    report_volume,
)
from specima.cli.reports_writeoffs import (
    report_writeoff_pace,
    report_writeoff_reasons,
    report_writeoff_share,
    report_writeoffs,
)
from specima.cli.results import result
from specima.cli.runs import run
from specima.cli.sample_files import sample_certificate_command, sample_import
from specima.cli.sample_lifecycle import sample_archive, sample_dispose
from specima.cli.sample_parts import sample_aliquots, sample_split
from specima.cli.samples import sample
from specima.clock import SystemClock
from specima.errors import HireboundError, exit_status_for
from specima.logging import configure_logging
from specima.store.db import Database
from specima.telemetry import init_error_tracking

F = TypeVar("F", bound=Callable[..., Any])


@click.group()
@click.version_option(version=__version__, prog_name="specima")
@click.option(
    "--db",
    "db_path",
    envvar="SPECIMA_DB",
    default="specima.db",
    show_default=True,
    type=click.Path(dir_okay=False, path_type=Path),
    help="Path to the laboratory database.",
)
@click.option(
    "--actor",
    envvar="SPECIMA_ACTOR",
    default="cli",
    show_default=True,
    help="Name recorded on every change this command makes.",
)
@click.option("--json", "as_json", is_flag=True, help="Emit JSON instead of text.")
@click.option("--verbose", is_flag=True, help="Write structured log records to stderr.")
@click.option(
    "--log-json/--log-text",
    "log_json",
    default=True,
    show_default=True,
    help="Log records as JSON.",
)
@click.pass_context
def main(
    ctx: click.Context, db_path: Path, actor: str, as_json: bool, verbose: bool, log_json: bool
) -> None:
    """Specima: environmental testing laboratory operations."""
    level = "info" if verbose else os.environ.get("SPECIMA_LOG_LEVEL", "warning")
    configure_logging(level=level, json_output=log_json)
    init_error_tracking()
    ctx.obj = {"db_path": db_path, "actor": actor, "as_json": as_json}


def _database(ctx: click.Context) -> Database:
    return Database(ctx.obj["db_path"], SystemClock()).open()


def run_cli() -> int:
    """Entry point used by the console script, returning the exit status."""
    try:
        main(standalone_mode=False)
    except SystemExit as exit_signal:
        return int(exit_signal.code or 0)
    except HireboundError as error:
        click.echo(str(error), err=True)
        return exit_status_for(error)
    return 0


for _group in (
    catalog,
    site,
    test,
    run,
    result,
    invoice,
    payment,
    report,
    db,
    client,
    sample,
    instrument,
):
    main.add_command(_group)

payment.add_command(payment_reconcile)
payment.add_command(payment_reconcile_all)
payment.add_command(payment_unapply)
payment.add_command(payment_split)
payment.add_command(payment_apply_all)
payment.add_command(payment_apply_credit)

sample.add_command(sample_split)
sample.add_command(sample_aliquots)
sample.add_command(sample_import)
sample.add_command(sample_certificate_command)
sample.add_command(sample_archive)
sample.add_command(sample_dispose)

report.add_command(report_due)
report.add_command(report_due_weekday)
report.add_command(report_qc_loss)
report.add_command(report_qc_warn_streak)
report.add_command(report_qc_chart)
report.add_command(report_qc_expired)
report.add_command(report_qc_material_life)
report.add_command(report_verification_lag)
report.add_command(report_stale_drafts)
report.add_command(report_credit_method)
report.add_command(report_custody_gaps)
report.add_command(report_courier_lag)
report.add_command(report_permit_limits)
report.add_command(report_run_verdicts)
report.add_command(report_rush_method)
report.add_command(report_run_size)
report.add_command(report_unguarded_runs)
report.add_command(report_price_drift)
report.add_command(report_analyte_mix)
report.add_command(report_analyst_mix)
report.add_command(report_chain_dwell)
report.add_command(report_client_price_drift)
report.add_command(report_client_turnaround_drift)
report.add_command(report_qualifier_mix)
report.add_command(report_matrix_mix)
report.add_command(report_method_readiness)
report.add_command(report_method_drift)
report.add_command(report_intake_weekday)
report.add_command(report_intake_condition)
report.add_command(report_hold_usage)
report.add_command(report_hold_clash)
report.add_command(report_dilution_limit)
report.add_command(report_outage_clash)
report.add_command(report_compliance)
report.add_command(report_effort_share)
report.add_command(report_price_index)
report.add_command(report_site_effort)
report.add_command(report_site_revenue)
report.add_command(report_sites)
report.add_command(report_trend)
report.add_command(report_aging)
report.add_command(report_aliquot_gap)
report.add_command(report_amendments)
report.add_command(report_amendment_methods)
report.add_command(report_client_balance)
report.add_command(report_movements)
report.add_command(report_client_credit)
report.add_command(report_credit_age)
report.add_command(report_credit_headroom)
report.add_command(report_plan_book)
report.add_command(report_plan_history)
report.add_command(report_plan_schedule)
report.add_command(report_plan_shortfall)
report.add_command(report_provision)
report.add_command(report_provision_movement)
report.add_command(report_billing_lag)
report.add_command(report_void_invoices)
report.add_command(report_void_reasons)
report.add_command(report_bench_capacity)
report.add_command(report_instrument_load)
report.add_command(report_instrument_qc)
report.add_command(report_client_concentration)
report.add_command(report_client_growth)
report.add_command(report_client_lifetime)
report.add_command(report_client_price)
report.add_command(report_client_cancel)
report.add_command(report_client_matrix)
report.add_command(report_contact_coverage)
report.add_command(report_stopped_clients)
report.add_command(report_receipt_lag)
report.add_command(report_rejection_pace)
report.add_command(report_rejection_value)
report.add_command(report_rejections)
report.add_command(report_rejection_reasons)
report.add_command(report_rework_methods)
report.add_command(report_site_intake)
report.add_command(report_aliquot_usage)
report.add_command(report_cancel_reasons)
report.add_command(report_container_mix)
report.add_command(report_requeue_reasons)
report.add_command(report_price_gap)
report.add_command(report_receivables)
report.add_command(report_receipt_weekday)
report.add_command(report_receivable_trend)
report.add_command(report_part_payments)
report.add_command(report_quote_expiry)
report.add_command(report_quote_funnel)
report.add_command(report_quote_concession)
report.add_command(report_quote_conversion)
report.add_command(report_quote_response)
report.add_command(report_quote_invoice_lag)
report.add_command(report_quote_price_gap)
report.add_command(report_quote_lapsed)
report.add_command(report_retention)
report.add_command(report_retention_summary)
report.add_command(report_store_load)
report.add_command(report_revenue)
report.add_command(report_revenue_month)
report.add_command(report_bench_value)
report.add_command(report_revenue_by_kind)
report.add_command(report_rush_revenue)
report.add_command(report_rush_pace)
report.add_command(report_rush_share)
report.add_command(report_revenue_method)
report.add_command(report_revenue_quarter)
report.add_command(report_statement)
report.add_command(report_sample_value)
report.add_command(report_volume)
report.add_command(report_tax_by_client)
report.add_command(report_tax_month)
report.add_command(report_tax_quarter)
report.add_command(report_vat)
report.add_command(report_zero_rated)
report.add_command(report_chase)
report.add_command(report_chase_effect)
report.add_command(report_settlement_days)
report.add_command(report_late_fees)
report.add_command(report_invoice_fate)
report.add_command(report_invoice_size)
report.add_command(report_late_fee_candidates)
report.add_command(report_ledger)
report.add_command(report_reminders)
report.add_command(report_hold_extensions)
report.add_command(report_hold_value)
report.add_command(report_hold_trend)
report.add_command(report_extension_reasons)
report.add_command(report_instrument_downtime)
report.add_command(report_downtime_pace)
report.add_command(report_instrument_cost)
report.add_command(report_instrument_cost_pace)
report.add_command(report_instrument_idle)
report.add_command(report_instrument_dependency)
report.add_command(report_instrument_payback)
report.add_command(report_instrument_revenue)
report.add_command(report_maintenance)
report.add_command(report_method_volume)
report.add_command(report_cashflow)
report.add_command(report_credit_reasons)
report.add_command(report_credit_cover)
report.add_command(report_credit_note_age)
report.add_command(report_credit_pace)
report.add_command(report_credit_share)
report.add_command(report_credit_usage)
report.add_command(report_credits)
report.add_command(report_exposure)
report.add_command(report_receipts)
report.add_command(report_collection_rate)
report.add_command(report_payment_mix)
report.add_command(report_receipts_month)
report.add_command(report_card_share_pace)
report.add_command(report_receipts_pace)
report.add_command(report_dso)
report.add_command(report_dso_over_terms)
report.add_command(report_dso_pace)
report.add_command(report_dso_month)
report.add_command(report_cashbook)
report.add_command(report_forecast)
report.add_command(report_refund_share)
report.add_command(report_refunds)
report.add_command(report_writeoff_candidates)
report.add_command(report_writeoff_pace)
report.add_command(report_writeoff_reasons)
report.add_command(report_writeoff_share)
report.add_command(report_writeoffs)
report.add_command(report_audit_money)
report.add_command(report_application_lag)
report.add_command(report_unapplied_age)
report.add_command(report_unapplied_by_client)
report.add_command(report_unbilled)
report.add_command(report_unbilled_age)
report.add_command(report_unbilled_method)
report.add_command(report_unbilled_trend)
report.add_command(report_deposit_slip)

invoice.add_command(invoice_remind)
invoice.add_command(invoice_reminders)
invoice.add_command(invoice_lines)
invoice.add_command(invoice_explain_command)
invoice.add_command(invoice_add_line)
invoice.add_command(invoice_remove_line)
invoice.add_command(invoice_late_fee)
invoice.add_command(invoice_discount)
invoice.add_command(invoice_reissue)
invoice.add_command(invoice_write_off)
invoice.add_command(invoice_bill_all)
invoice.add_command(invoice_write_off_all)
invoice.add_command(invoice_remind_all)
invoice.add_command(invoice_plan)
invoice.add_command(invoice_plans)
invoice.add_command(invoice_plan_change)
invoice.add_command(invoice_plan_record)
invoice.add_command(invoice_plan_release)

quote.add_command(quote_invoice)

main.add_command(quote)
main.add_command(price)
main.add_command(doctor)
main.add_command(metrics)


if __name__ == "__main__":  # pragma: no cover - exercised through the console script
    sys.exit(run_cli())
