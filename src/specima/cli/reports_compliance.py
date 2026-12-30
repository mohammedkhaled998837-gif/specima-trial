"""Compliance reports: what was assessed against a permit, per site and by month.

Kept apart from the operational and money reports for the same reason the store is
split by aggregate: a module that answers three kinds of question grows past what
a reader can hold, and the p90 file size is a real signal.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import command_scope, emit_table, out_option
from specima.store.compliance_reports import compliance_summary, compliance_trend, sites_summary
from specima.store.db import Database

CLIENT_HELP = "Account code of the client."
SITE_COLUMNS = ("site", "name", "samples", "assessed", "passed", "failed", "indeterminate")
WINDOW_START = "Window start, ISO 8601 instant."
WINDOW_END = "Window end, ISO 8601 instant."


def client_window_options(command: Callable[..., Any]) -> Callable[..., Any]:
    """The three options every client report takes, declared once."""
    decorated = click.option("--to", "until", required=True, help=WINDOW_END)(command)
    decorated = click.option("--from", "since", required=True, help=WINDOW_START)(decorated)
    return click.option("--client", "client_code", required=True, help=CLIENT_HELP)(decorated)


@click.command("compliance")
@client_window_options
@click.option("--site", "site_code", default=None, help="Only this monitoring site.")
@command_scope(write=False)
def report_compliance(
    ctx: click.Context,
    database: Database,
    client_code: str,
    since: str,
    until: str,
    site_code: str | None,
) -> None:
    """Judge a client's released results against their permit limits."""
    summary = compliance_summary(
        database,
        client_code=client_code,
        since=since,
        until=until,
        site_code=site_code,
    )
    rows = [
        {
            "sample": entry["sample"],
            "analyte": entry["analyte"],
            "value": entry["value"],
            "unit": entry["unit"],
            "limit": entry["limit"],
            "verdict": entry["verdict"],
        }
        for entry in summary["exceedances"]
    ]
    text = pair_lines(
        [
            ("client", summary["client"]),
            ("site", summary["site"]),
            ("samples", summary["samples"]),
            ("assessed", summary["assessed"]),
            ("passed", summary["passed"]),
            ("failed", summary["failed"]),
            ("indeterminate", summary["indeterminate"]),
        ]
    )
    failures = table(
        rows,
        ["sample", "analyte", "value", "unit", "limit", "verdict"],
        empty="no exceedances",
    )
    emit_for(ctx, summary, text=f"{text}\n\nfailures:\n{failures}")
    if summary["failed"]:
        raise SystemExit(1)


@click.command("sites")
@client_window_options
@out_option("Write the per-site table here as a delimited file.")
@command_scope(write=False)
def report_sites(
    ctx: click.Context,
    database: Database,
    client_code: str,
    since: str,
    until: str,
    target: Path | None,
) -> None:
    """Per-site compliance for a client: what was assessed and what failed."""
    rows = sites_summary(database, client_code=client_code, since=since, until=until)
    emit_table(
        ctx,
        rows,
        SITE_COLUMNS,
        target=target,
        empty="no monitoring sites for this client",
    )


@click.command("trend")
@client_window_options
@command_scope(write=False)
def report_trend(
    ctx: click.Context, database: Database, client_code: str, since: str, until: str
) -> None:
    """Month by month, per site: what was assessed and what failed."""
    rows = compliance_trend(database, client_code=client_code, since=since, until=until)
    emit_for(
        ctx,
        rows,
        text=table(
            rows,
            ["site", "month", "samples", "assessed", "passed", "failed", "indeterminate"],
            empty="no samples in this window",
        ),
    )
