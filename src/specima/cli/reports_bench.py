"""Bench planning: what has to be run before its hold window closes.

`report overdue` says what is already late; this says what is about to be. It is
its own module because it is its own question, and because the report commands
are split by the question they answer rather than by the word "report".
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import click

from specima.cli.render import emit_for, table
from specima.cli.support import (
    ReportSpec,
    command_scope,
    emit_table,
    moment_report,
    out_option,
    report_table,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.aliquot_gap import aliquot_gap
from specima.store.analyst_mix import analyst_mix
from specima.store.analyte_mix import analyte_mix
from specima.store.chain_dwell import chain_dwell
from specima.store.client_cancel import client_cancel
from specima.store.client_matrix import client_matrix
from specima.store.client_price_drift import client_price_drift
from specima.store.client_turnaround_drift import client_turnaround_drift
from specima.store.clients import ClientRepository
from specima.store.courier_lag import courier_lag
from specima.store.credit_method import credit_method
from specima.store.custody_gaps import custody_gaps
from specima.store.db import Database
from specima.store.dilution_limit import dilution_limit
from specima.store.due_weekday import due_weekday
from specima.store.hold_clash import hold_clash
from specima.store.hold_usage import hold_usage
from specima.store.instrument_qc import instrument_qc
from specima.store.intake_condition import intake_condition
from specima.store.intake_weekday import intake_weekday
from specima.store.matrix_mix import matrix_mix
from specima.store.method_drift import method_drift
from specima.store.method_readiness import method_readiness
from specima.store.outage_clash import outage_clash
from specima.store.permit_limits import permit_limits
from specima.store.price_drift import price_drift
from specima.store.qc_chart import qc_chart
from specima.store.qc_expired import qc_expired
from specima.store.qc_loss import qc_loss
from specima.store.qc_material_life import qc_material_life
from specima.store.qc_warn_streak import qc_warn_streak
from specima.store.qualifier_mix import qualifier_mix
from specima.store.receipt_weekday import receipt_weekday
from specima.store.reports import coming_due
from specima.store.run_size import run_size
from specima.store.run_verdicts import run_verdicts
from specima.store.rush_method import rush_method
from specima.store.stale_drafts import stale_drafts
from specima.store.unguarded_runs import unguarded_runs
from specima.store.verification_lag import verification_lag

DUE_COLUMNS = ("sample", "matrix", "status", "due_at", "hours_left", "rush")


@click.command("due")
@click.option("--at", "moment", required=True, help="Instant to plan from, ISO 8601.")
@click.option(
    "--within-hours", default=48, show_default=True, type=int, help="How far ahead to look."
)
@click.option("--client", "client_code", default=None, help="Only this client's work.")
@click.option("--matrix", "matrix", default=None, help="Only samples of this matrix.")
@out_option("Write the list here as a delimited file for the shift handover.")
@command_scope(write=False)
def report_due(
    ctx: click.Context,
    database: Database,
    moment: str,
    within_hours: int,
    client_code: str | None,
    matrix: str | None,
    target: Path | None,
) -> None:
    """Tests whose hold window closes inside the horizon, soonest first."""
    client_id = None
    if client_code is not None:
        client_id = ClientRepository(database).by_code_or_fail(client_code).id
    rows = coming_due(
        database, at=moment, within_hours=within_hours, client_id=client_id, matrix=matrix
    )
    if target is not None:
        emit_table(
            ctx,
            rows,
            DUE_COLUMNS,
            target=target,
            empty="nothing falls due in this window",
        )
        return
    emit_for(
        ctx,
        rows,
        text=table(rows, list(DUE_COLUMNS), empty="nothing falls due in this window"),
    )


LOSS_COLUMNS = ("method", "name", "runs", "tests", "value_cents", "per_run_cents")

report_qc_loss = window_report(
    ReportSpec(
        "qc-loss",
        without_client(qc_loss),
        LOSS_COLUMNS,
        "no run failed its controls in this window",
        "What the runs that failed their controls were worth, method by method.",
        "Write the methods here as a delimited file for the budget.",
        footer=summed_footer("value_cents", "cents lost", "methods"),
    ),
    with_client=False,
)


CHART_COLUMNS = (
    "at",
    "material",
    "level",
    "method",
    "analyte",
    "value",
    "mean",
    "sd",
    "z_bp",
    "flag",
    "verdict",
)


@click.command("qc-chart")
@click.option("--from", "since", required=True, help="First day of the window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the window, YYYY-MM-DD.")
@click.option("--material", default=None, help="Only this control material's code.")
@click.option("--analyte", default=None, help="Only this analyte's code.")
@out_option("Write the points here as a delimited file for the quality file.")
@command_scope(write=False)
def report_qc_chart(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    material: str | None,
    analyte: str | None,
    target: Path | None,
) -> None:
    """Every control point in a window, with how far it sat from its mean."""
    rows = qc_chart(database, since=since, until=until, material=material, analyte=analyte)
    emit_table(ctx, rows, CHART_COLUMNS, target=target, empty="no control result in this window")


CLASH_COLUMNS = (
    "sample",
    "matrix",
    "method",
    "analyte",
    "collected_at",
    "hold_deadline",
    "due_at",
    "gap_hours",
    "rush",
    "status",
)

report_hold_clash = moment_report(
    ReportSpec(
        "hold-clash",
        hold_clash,
        CLASH_COLUMNS,
        "no open test is promised for a day its hold time cannot reach",
        "Tests whose hold time ends before the day they are due, the widest gap first.",
        "Write the tests here as a delimited file for the order review.",
        client_help="Only this client's tests.",
    )
)


OUTAGE_COLUMNS = (
    "sample",
    "method",
    "analyte",
    "instrument",
    "name",
    "due_at",
    "outage_from",
    "outage_to",
    "days_in_outage",
    "days_left",
)

report_outage_clash = moment_report(
    ReportSpec(
        "outage-clash",
        outage_clash,
        OUTAGE_COLUMNS,
        "no test falls due inside an outage of its own instrument",
        "Tests due while their instrument is off the bench, the worst squeeze first.",
        "Write the tests here as a delimited file for the maintenance review.",
        client_help="Only this client's tests.",
    )
)


EXPIRED_COLUMNS = (
    "at",
    "material",
    "lot",
    "expiry_on",
    "days_past",
    "method",
    "analyte",
    "value",
    "verdict",
    "run",
)

report_qc_expired = window_report(
    ReportSpec(
        "qc-expired",
        without_client(qc_expired),
        EXPIRED_COLUMNS,
        "no control was run on an expired material in this window",
        "Control results run on a material past its expiry date, the oldest first.",
        "Write the controls here as a delimited file for the quality file.",
    ),
    with_client=False,
)


DILUTION_COLUMNS = (
    "sample",
    "collected_at",
    "analyte",
    "method",
    "unit",
    "dilution",
    "reporting_limit",
    "diluted_limit",
    "permit_limit",
    "unit_matches",
    "gap",
)

report_dilution_limit = window_report(
    ReportSpec(
        "dilution-limit",
        without_client(dilution_limit),
        DILUTION_COLUMNS,
        "no diluted result reports above its permit limit in this window",
        "Released results whose dilution pushed the reporting limit past the permit limit.",
        "Write the results here as a delimited file for the compliance file.",
    ),
    with_client=False,
)


LIFE_COLUMNS = (
    "material",
    "lot",
    "level",
    "method",
    "expiry_on",
    "first_use",
    "last_use",
    "days_spanned",
    "runs",
    "controls",
    "days_left",
    "expired_in_window",
)

report_qc_material_life = window_report(
    ReportSpec(
        "qc-material-life",
        without_client(qc_material_life),
        LIFE_COLUMNS,
        "no control lot was used in this window",
        "How far each control lot went, and how much shelf life it has left.",
        "Write the lots here as a delimited file for the ordering plan.",
    ),
    with_client=False,
)


LAG_COLUMNS = (
    "analyst",
    "entered",
    "verified",
    "waiting",
    "average_hours",
    "oldest_pending_days",
)

report_verification_lag = window_report(
    ReportSpec(
        "verification-lag",
        without_client(verification_lag),
        LAG_COLUMNS,
        "no result was entered in this window",
        "Who entered the results, and how many are still waiting to be checked.",
        "Write the queues here as a delimited file for the shift handover.",
        footer=summed_footer("waiting", "results waiting", "analysts"),
    ),
    with_client=False,
)


DRAFT_COLUMNS = ("kind", "number", "client", "status", "opened_on", "days_open", "amount_cents")

report_stale_drafts = moment_report(
    ReportSpec(
        "stale-drafts",
        stale_drafts,
        DRAFT_COLUMNS,
        "no draft or quote has been open that long",
        "Draft invoices and open quotes older than the age, the oldest first.",
        "Write the documents here as a delimited file for the weekly review.",
    ),
    days=30,
    help_text="How old a document must be to count as stale, in days.",
)


GAP_COLUMNS = ("sample", "client", "collected_at", "status", "events", "trail")

report_custody_gaps = window_report(
    ReportSpec(
        "custody-gaps",
        custody_gaps,
        GAP_COLUMNS,
        "every sample in this window has a receipt on its chain",
        "Samples with no receipt on their chain of custody, the released ones first.",
        "Write the samples here as a delimited file for the audit file.",
        client_help="Only this client's samples.",
    )
)


LIMIT_COLUMNS = (
    "site",
    "site_name",
    "analyte",
    "limit",
    "effective_from",
    "effective_to",
    "judged",
)


@click.command("permit-limits")
@click.option("--at", "moment", required=True, help="The day to read the limits at, YYYY-MM-DD.")
@click.option("--site", "site_code", default=None, help="Only this monitoring site's code.")
@out_option("Write the limits here as a delimited file for the permit review.")
@command_scope(write=False)
def report_permit_limits(
    ctx: click.Context, database: Database, moment: str, site_code: str | None, target: Path | None
) -> None:
    """The permit limits in force on a day, and how much work was judged under each."""
    rows = permit_limits(database, at=moment, site_code=site_code)
    emit_table(
        ctx, rows, LIMIT_COLUMNS, target=target, empty="no permit limit is in force that day"
    )


VERDICT_COLUMNS = (
    "method",
    "name",
    "runs",
    "controls",
    "passed",
    "warned",
    "failed",
    "warn_bp",
    "fail_bp",
)

report_run_verdicts = window_report(
    ReportSpec(
        "run-verdicts",
        without_client(run_verdicts),
        VERDICT_COLUMNS,
        "no control was recorded in this window",
        "How the controls came out, method by method, the worst first.",
        "Write the methods here as a delimited file for the quality review.",
        footer=summed_footer("failed", "controls failed", "methods"),
    ),
    with_client=False,
)


PRICE_COLUMNS = ("method", "name", "quarter", "tests", "billed_cents", "per_test_cents")

report_price_drift = window_report(
    ReportSpec(
        "price-drift",
        without_client(price_drift),
        PRICE_COLUMNS,
        "nothing was billed in this window",
        "What one test on each method was billed at, quarter by quarter.",
        "Write the quarters here as a delimited file for the commercial review.",
        footer=summed_footer("billed_cents", "cents billed", "lines"),
    ),
    with_client=False,
)

ANALYST_COLUMNS = ("analyst", "custody", "entered", "verified", "runs", "total")

report_analyst_mix = window_report(
    ReportSpec(
        "analyst-mix",
        without_client(analyst_mix),
        ANALYST_COLUMNS,
        "nobody did any of this work in this window",
        "What each person did in the window, split by hand-overs, entries, checks and runs.",
        "Write the people here as a delimited file for the rota review.",
        footer=summed_footer("total", "work items", "people"),
    ),
    with_client=False,
)

DWELL_COLUMNS = ("client", "name", "samples", "bench_days", "check_days", "worst_days", "unchecked")

report_chain_dwell = window_report(
    ReportSpec(
        "chain-dwell",
        without_client(chain_dwell),
        DWELL_COLUMNS,
        "no sample was booked in during this window",
        "How many days each client's samples spent on the bench and at the desk.",
        "Write the clients here as a delimited file for the operations review.",
        footer=summed_footer("samples", "samples received", "clients"),
    ),
    with_client=False,
)

QUALIFIER_COLUMNS = (
    "method",
    "name",
    "results",
    "non_detect",
    "estimated",
    "rejected",
    "diluted",
    "non_detect_bp",
)

report_qualifier_mix = window_report(
    ReportSpec(
        "qualifier-mix",
        without_client(qualifier_mix),
        QUALIFIER_COLUMNS,
        "no result was recorded in this window",
        "How much of each method's output was a non-detect, an estimate or a rejection.",
        "Write the methods here as a delimited file for the method review.",
        footer=summed_footer("results", "results recorded", "methods"),
    ),
    with_client=False,
)

MATRIX_COLUMNS = ("matrix", "samples", "tests", "tests_per_sample", "billed_cents", "share_bp")

report_matrix_mix = window_report(
    ReportSpec(
        "matrix-mix",
        without_client(matrix_mix),
        MATRIX_COLUMNS,
        "no sample was booked in during this window",
        "What kind of work came in: the tests each matrix carried and what they were billed at.",
        "Write the matrices here as a delimited file for the operations review.",
        footer=summed_footer("billed_cents", "cents billed", "matrices"),
    ),
    with_client=False,
)


READINESS_COLUMNS = (
    "method",
    "name",
    "instrument",
    "analytes",
    "guarded",
    "unguarded",
    "unpriced",
    "gaps",
)


@click.command("method-readiness")
@out_option("Write the methods here as a delimited file for the setup work.")
@command_scope(write=False)
def report_method_readiness(ctx: click.Context, database: Database, target: Path | None) -> None:
    """What each method is missing before it can be run and billed."""
    report_table(
        ctx,
        method_readiness(database),
        READINESS_COLUMNS,
        target=target,
        empty="no methods in the catalogue",
        footer=_gap_footer,
    )


def _gap_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How many of the methods on the list carry a gap."""
    gapped = sum(1 for row in rows if row["gaps"])
    return f"\n{gapped} of {len(rows)} methods with a gap to close"


WEEKDAY_COLUMNS = ("weekday", "samples", "tests", "share_bp")

report_intake_weekday = window_report(
    ReportSpec(
        "intake-weekday",
        without_client(intake_weekday),
        WEEKDAY_COLUMNS,
        "no sample was booked in during this window",
        "Which day of the week brings the samples in, the busiest first.",
        "Write the week here as a delimited file for the rota.",
        footer=summed_footer("samples", "samples received", "weekdays"),
    ),
    with_client=False,
)

COURIER_COLUMNS = ("counterparty", "samples", "mean_days", "worst_days", "late")


@click.command("courier-lag")
@click.option("--from", "since", required=True, help="First day of the window, YYYY-MM-DD.")
@click.option("--to", "until", required=True, help="Last day of the window, YYYY-MM-DD.")
@click.option(
    "--horizon-days",
    "horizon_days",
    default=3,
    show_default=True,
    type=int,
    help="Days after which a hand-over counts as late.",
)
@out_option("Write the hand-overs here as a delimited file for the courier review.")
@command_scope(write=False)
def report_courier_lag(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    horizon_days: int,
    target: Path | None,
) -> None:
    """Which hand-over brings the samples in late, and by how much."""
    report_table(
        ctx,
        courier_lag(database, since=since, until=until, horizon_days=horizon_days),
        COURIER_COLUMNS,
        target=target,
        empty="no receipt was signed in this window",
        footer=_late_footer,
    )


def _late_footer(rows: Sequence[Mapping[str, Any]]) -> str:
    """How many hand-overs came in past the horizon."""
    late = sum(int(row["late"]) for row in rows)
    return f"\n{late} hand-overs past the horizon"


CONDITION_COLUMNS = (
    "client",
    "name",
    "samples",
    "temp_missing",
    "unsealed",
    "rejected",
    "flagged",
    "flagged_bp",
)

report_intake_condition = window_report(
    ReportSpec(
        "intake-condition",
        without_client(intake_condition),
        CONDITION_COLUMNS,
        "no sample was booked in during this window",
        "How many samples arrived with no temperature recorded or a broken seal.",
        "Write the clients here as a delimited file for the intake review.",
        footer=summed_footer("flagged", "samples flagged", "clients"),
    ),
    with_client=False,
)

RUN_SIZE_COLUMNS = (
    "method",
    "name",
    "runs",
    "tests",
    "mean_tests",
    "biggest",
    "smallest",
    "singles",
)

report_run_size = window_report(
    ReportSpec(
        "run-size",
        without_client(run_size),
        RUN_SIZE_COLUMNS,
        "no run was started in this window",
        "How many tests each run carries, and how many runs carry only one.",
        "Write the methods here as a delimited file for the bench planning.",
        footer=summed_footer("singles", "single-test runs", "methods"),
    ),
    with_client=False,
)

UNGUARDED_COLUMNS = ("method", "name", "runs", "unguarded", "unguarded_bp")

report_unguarded_runs = window_report(
    ReportSpec(
        "unguarded-runs",
        without_client(unguarded_runs),
        UNGUARDED_COLUMNS,
        "no run finished in this window",
        "The completed runs that carried no control, method by method.",
        "Write the methods here as a delimited file for the quality file.",
        footer=summed_footer("unguarded", "runs with no control", "methods"),
    ),
    with_client=False,
)

DRIFT_COLUMNS = (
    "method",
    "name",
    "tests",
    "prior_tests",
    "share_bp",
    "prior_share_bp",
    "change_bp",
)

report_method_drift = window_report(
    ReportSpec(
        "method-drift",
        without_client(method_drift),
        DRIFT_COLUMNS,
        "no test was ordered in this window",
        "Which methods took a bigger share of the bench than in the period before.",
        "Write the methods here as a delimited file for the capacity review.",
        footer=summed_footer("tests", "tests ordered", "methods"),
    ),
    with_client=False,
)

HOLD_USAGE_COLUMNS = ("method", "name", "results", "mean_days", "hold_days", "used_bp", "over")

report_hold_usage = window_report(
    ReportSpec(
        "hold-usage",
        without_client(hold_usage),
        HOLD_USAGE_COLUMNS,
        "no result was entered in this window",
        "How much of each method's hold window the work used, the closest to the limit first.",
        "Write the methods here as a delimited file for the bench review.",
        footer=summed_footer("over", "results past the hold", "methods"),
    ),
    with_client=False,
)

TURNAROUND_COLUMNS = ("client", "name", "samples", "mean_days", "prior_mean_days", "change_tenths")

report_client_turnaround_drift = window_report(
    ReportSpec(
        "client-turnaround-drift",
        without_client(client_turnaround_drift),
        TURNAROUND_COLUMNS,
        "no result was checked in this window",
        "Whether each client's work is coming back faster or slower than the period before.",
        "Write the clients here as a delimited file for the account review.",
        footer=summed_footer("samples", "samples checked", "clients"),
    ),
    with_client=False,
)

STREAK_COLUMNS = ("method", "name", "controls", "warns", "fails", "longest_streak")

report_qc_warn_streak = window_report(
    ReportSpec(
        "qc-warn-streak",
        without_client(qc_warn_streak),
        STREAK_COLUMNS,
        "no control was recorded in this window",
        "How many runs in a row each method's controls warned, the longest streak first.",
        "Write the methods here as a delimited file for the quality file.",
        footer=summed_footer("fails", "controls failed", "methods"),
    ),
    with_client=False,
)

CLIENT_MATRIX_COLUMNS = ("client", "name", "matrix", "samples", "tests", "share_bp")

report_client_matrix = window_report(
    ReportSpec(
        "client-matrix",
        client_matrix,
        CLIENT_MATRIX_COLUMNS,
        "no client sent a sample in this window",
        "What each client sends: the matrices their samples arrived as, and each one's share.",
        "Write the clients here as a delimited file for the account review.",
        footer=summed_footer("samples", "samples received", "client and matrix pairs"),
    ),
    with_client=True,
)

ANALYTE_COLUMNS = ("analyte", "name", "method", "tests", "samples", "billed_cents", "share_bp")

report_analyte_mix = window_report(
    ReportSpec(
        "analyte-mix",
        without_client(analyte_mix),
        ANALYTE_COLUMNS,
        "no test was ordered in this window",
        "Which analytes the bench measures, and what each one earned.",
        "Write the analytes here as a delimited file for the reagent order.",
        footer=summed_footer("billed_cents", "cents billed", "analytes"),
    ),
    with_client=False,
)

CREDIT_METHOD_COLUMNS = ("method", "name", "credits", "credited_cents", "share_bp")

report_credit_method = window_report(
    ReportSpec(
        "credit-method",
        without_client(credit_method),
        CREDIT_METHOD_COLUMNS,
        "no credit note was issued in this window",
        "Which methods the money came back from, the most credited first.",
        "Write the methods here as a delimited file for the quality review.",
        footer=summed_footer("credited_cents", "cents credited", "methods"),
    ),
    with_client=False,
)

RUSH_METHOD_COLUMNS = ("method", "name", "tests", "rush_tests", "rush_bp", "premium_cents")

report_rush_method = window_report(
    ReportSpec(
        "rush-method",
        without_client(rush_method),
        RUSH_METHOD_COLUMNS,
        "no test was ordered in this window",
        "What the rush premium is worth, method by method.",
        "Write the methods here as a delimited file for the rota review.",
        footer=summed_footer("premium_cents", "cents of premium", "methods"),
    ),
    with_client=False,
)

DUE_WEEKDAY_COLUMNS = ("weekday", "tests", "samples", "share_bp")

report_due_weekday = window_report(
    ReportSpec(
        "due-weekday",
        without_client(due_weekday),
        DUE_WEEKDAY_COLUMNS,
        "no test falls due in this window",
        "Which day of the week the bench's promises fall on, Sunday first.",
        "Write the week here as a delimited file for the rota.",
        footer=summed_footer("tests", "tests due", "weekdays"),
    ),
    with_client=False,
)

CLIENT_CANCEL_COLUMNS = ("client", "name", "tests", "cancelled", "cancel_bp", "lost_cents")

report_client_cancel = window_report(
    ReportSpec(
        "client-cancel",
        client_cancel,
        CLIENT_CANCEL_COLUMNS,
        "no client ordered a test in this window",
        "How much of each client's ordered work was called off, the largest share first.",
        "Write the clients here as a delimited file for the account review.",
        footer=summed_footer("lost_cents", "cents called off", "clients"),
    ),
    with_client=True,
)

ALIQUOT_GAP_COLUMNS = ("client", "name", "aliquots", "used", "unused", "unused_bp")

report_aliquot_gap = window_report(
    ReportSpec(
        "aliquot-gap",
        aliquot_gap,
        ALIQUOT_GAP_COLUMNS,
        "no sample was split into aliquots in this window",
        "The aliquot parts no test took, the client with the most unused first.",
        "Write the clients here as a delimited file for the consumables review.",
        footer=summed_footer("unused", "parts unused", "clients"),
    ),
    with_client=True,
)

INSTRUMENT_QC_COLUMNS = (
    "instrument",
    "name",
    "controls",
    "passed",
    "warned",
    "failed",
    "off_target_bp",
)

report_instrument_qc = window_report(
    ReportSpec(
        "instrument-qc",
        without_client(instrument_qc),
        INSTRUMENT_QC_COLUMNS,
        "no control was recorded on an instrument in this window",
        "How the controls came out on each instrument, the one that failed most first.",
        "Write the instruments here as a delimited file for the service review.",
        footer=summed_footer("failed", "controls failed", "instruments"),
    ),
    with_client=False,
)

RECEIPT_WEEKDAY_COLUMNS = ("weekday", "receipts", "amount_cents", "share_bp")

report_receipt_weekday = window_report(
    ReportSpec(
        "receipt-weekday",
        without_client(receipt_weekday),
        RECEIPT_WEEKDAY_COLUMNS,
        "no payment was received in this window",
        "Which day of the week the money arrives, Sunday first.",
        "Write the week here as a delimited file for the cash desk rota.",
        footer=summed_footer("amount_cents", "cents received", "weekdays"),
    ),
    with_client=False,
)

CLIENT_PRICE_DRIFT_COLUMNS = (
    "client",
    "name",
    "tests",
    "mean_cents",
    "prior_mean_cents",
    "change_cents",
)

report_client_price_drift = window_report(
    ReportSpec(
        "client-price-drift",
        client_price_drift,
        CLIENT_PRICE_DRIFT_COLUMNS,
        "no client was billed in this window",
        "Whether each client pays more or less for a test than the period before, the rise first.",
        "Write the clients here as a delimited file for the account review.",
        footer=summed_footer("change_cents", "cents of change", "clients"),
    ),
    with_client=True,
)
