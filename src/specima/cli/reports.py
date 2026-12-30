"""Report commands: turnaround, workload and what is overdue."""

from pathlib import Path

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import command_scope, emit_table, out_option
from specima.store.clients import ClientRepository
from specima.store.compliance_reports import control_summary
from specima.store.custody import custody_gaps
from specima.store.db import Database
from specima.store.reports import (
    instrument_usage,
    overdue,
    releases_by_day,
    turnaround,
    turnaround_by_method,
    workload,
)

CLIENT_HELP = "Account code of the client."
WINDOW_START = "Window start, ISO 8601 instant."
WINDOW_END = "Window end, ISO 8601 instant."


@click.group()
def report() -> None:
    """Operational reports."""


@report.command("tat")
@click.option("--from", "since", required=True, help="Window start, ISO 8601 instant.")
@click.option("--to", "until", required=True, help="Window end, ISO 8601 instant.")
@click.option(
    "--target-hours", default=48, show_default=True, type=int, help="Target turnaround in hours."
)
@click.option("--client", "client_code", default=None, help=CLIENT_HELP + " Only their work.")
@command_scope(write=False)
def report_tat(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    target_hours: int,
    client_code: str | None,
) -> None:
    """Turnaround for results released in a window."""
    client_id = None
    if client_code is not None:
        client_id = ClientRepository(database).by_code_or_fail(client_code).id
    summary = turnaround(
        database, since=since, until=until, target_minutes=target_hours * 60, client_id=client_id
    )
    days = releases_by_day(database, since=since, until=until, client_id=client_id)
    payload = summary.as_dict()
    payload["releases_by_day"] = days
    text = pair_lines(
        [
            ("released", summary.released),
            ("mean minutes", summary.mean_minutes),
            ("worst minutes", summary.worst_minutes),
            ("within target", f"{summary.within_target_percent}%"),
        ]
    )
    emit_for(ctx, payload, text=text)


@report.command("custody")
@click.option("--from", "since", required=True, help=WINDOW_START)
@click.option("--to", "until", required=True, help=WINDOW_END)
@command_scope(write=False)
def report_custody(ctx: click.Context, database: Database, since: str, until: str) -> None:
    """Samples whose chain of custody does not hold up."""
    gaps = custody_gaps(database, since=since, until=until)
    emit_table(
        ctx,
        gaps,
        ["sample", "status", "events", "receipts", "released", "problem"],
        empty="every sample in the window has a receipt on its chain",
    )


@report.command("methods")
@click.option("--from", "since", required=True, help=WINDOW_START)
@click.option("--to", "until", required=True, help=WINDOW_END)
@click.option(
    "--target-hours", default=48, show_default=True, type=int, help="Target turnaround in hours."
)
@click.option("--client", "client_code", default=None, help=CLIENT_HELP + " Only their work.")
@command_scope(write=False)
def report_methods(
    ctx: click.Context,
    database: Database,
    since: str,
    until: str,
    target_hours: int,
    client_code: str | None,
) -> None:
    """Turnaround for each method, worst first."""
    client_id = None
    if client_code is not None:
        client_id = ClientRepository(database).by_code_or_fail(client_code).id
    rows = turnaround_by_method(
        database,
        since=since,
        until=until,
        target_minutes=target_hours * 60,
        client_id=client_id,
    )
    rows.sort(key=lambda row: (row["met_target_percent"], -row["released"], row["method"]))
    emit_table(
        ctx,
        rows,
        ["method", "analyte", "released", "mean_minutes", "worst_minutes", "met_target_percent"],
        empty="nothing was released in this window",
    )


@report.command("workload")
@click.option("--client", "client_code", default=None, help=CLIENT_HELP + " Only their work.")
@command_scope(write=False)
def report_workload(ctx: click.Context, database: Database, client_code: str | None) -> None:
    """How many tests sit in each stage."""
    client_id = None
    if client_code is not None:
        client_id = ClientRepository(database).by_code_or_fail(client_code).id
    rows = workload(database, client_id=client_id)
    emit_for(
        ctx,
        rows,
        text=table(rows, ["status", "count"], empty="nothing on the bench"),
    )


@report.command("overdue")
@click.option("--at", "moment", required=True, help="Instant to judge lateness at, ISO 8601.")
@click.option("--client", "client_code", default=None, help="Only this client's work.")
@click.option("--matrix", "matrix", default=None, help="Only samples of this matrix.")
@command_scope(write=False)
def report_overdue(
    ctx: click.Context,
    database: Database,
    moment: str,
    client_code: str | None,
    matrix: str | None,
) -> None:
    """Tests past their due date that are not released."""
    client_id = None
    if client_code is not None:
        client_id = ClientRepository(database).by_code_or_fail(client_code).id
    rows = overdue(database, at=moment, client_id=client_id, matrix=matrix)
    emit_for(
        ctx,
        rows,
        text=table(rows, ["sample", "status", "due_at"], empty="nothing overdue"),
    )


@report.command("qc")
@click.option("--from", "since", required=True, help="Window start, ISO 8601 instant.")
@click.option("--to", "until", required=True, help="Window end, ISO 8601 instant.")
@command_scope(write=False)
def report_qc(ctx: click.Context, database: Database, since: str, until: str) -> None:
    """How each control material performed in a window."""
    rows = control_summary(database, since=since, until=until)
    emit_for(
        ctx,
        rows,
        text=table(
            rows,
            ["material", "lot", "level", "controls", "passed", "warned", "failed", "last_rule"],
            empty="no controls recorded in this window",
        ),
    )


INSTRUMENT_USAGE_COLUMNS = (
    "instrument",
    "name",
    "status",
    "calibration_due_on",
    "runs",
    "tests",
    "controls",
)


@report.command("instruments")
@click.option("--from", "since", required=True, help="Window start, ISO 8601 instant.")
@click.option("--to", "until", required=True, help="Window end, ISO 8601 instant.")
@out_option("Write the table here as a delimited file.")
@command_scope(write=False)
def report_instruments(
    ctx: click.Context, database: Database, since: str, until: str, target: Path | None
) -> None:
    """How much work each instrument carried in a window."""
    rows = instrument_usage(database, since=since, until=until)
    emit_table(
        ctx,
        rows,
        INSTRUMENT_USAGE_COLUMNS,
        target=target,
        empty="no instruments registered",
    )
