"""Result commands: entry, amendment, verification and release."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import click

from specima.cli.support import (
    command_scope,
    emit_record,
    emit_table,
    handle_errors,
    import_from_file,
    with_database,
    with_json,
)
from specima.store.audit import AuditLog
from specima.store.db import Database
from specima.store.files import RESULT_COLUMNS, as_csv, import_results, sample_results
from specima.store.result_queue import pending_results
from specima.store.results import Result, ResultRepository

QUALIFIER_HELP = "How the value is qualified: none, non_detect, estimated, rejected."


def value_options(command: Callable[..., Any]) -> Callable[..., Any]:
    """The value, qualifier and comment options that entry and amendment share."""
    command = click.option("--comment", default=None, help="Free-text note kept with the value.")(
        command
    )
    return click.option(
        "--qualifier",
        default="none",
        show_default=True,
        type=click.Choice(["none", "non_detect", "estimated", "rejected"]),
        help=QUALIFIER_HELP,
    )(command)


def _report(ctx: click.Context, result: Result) -> None:
    """Emit a result the same way for entry, amendment, verification and release."""
    emit_record(ctx, result, "id", "value", "qualifier", "status")


@click.group()
def result() -> None:
    """Results: entry, verification and release."""


@result.command("enter")
@click.argument("test_id")
@click.option("--value", required=True, help="Reported value, e.g. 7.4 or <0.5.")
@value_options
@command_scope(write=True)
def result_enter(
    ctx: click.Context,
    database: Database,
    test_id: str,
    value: str,
    qualifier: str,
    comment: str | None,
) -> None:
    """Enter the value for an ordered test."""
    entered = ResultRepository(database).enter_result(
        actor=ctx.obj["actor"],
        test_id=test_id,
        value=value,
        qualifier=qualifier,
        comment=comment,
    )
    _report(ctx, entered)


@result.command("amend")
@click.argument("result_id")
@click.option("--value", required=True, help="Corrected value, e.g. 7.6 or <0.5.")
@value_options
@command_scope(write=True)
def result_amend(
    ctx: click.Context,
    database: Database,
    result_id: str,
    value: str,
    qualifier: str,
    comment: str | None,
) -> None:
    """Amend a released result, keeping both values in the trail."""
    amended = ResultRepository(database).amend_result(
        actor=ctx.obj["actor"],
        result_id=result_id,
        value=value,
        qualifier=qualifier,
        comment=comment,
    )
    _report(ctx, amended)


@result.command("verify")
@click.argument("result_id")
@command_scope(write=True)
def result_verify(ctx: click.Context, database: Database, result_id: str) -> None:
    """Verify a draft result."""
    verified = ResultRepository(database).verify_result(actor=ctx.obj["actor"], result_id=result_id)
    _report(ctx, verified)


@result.command("release")
@click.argument("result_id")
@command_scope(write=True)
def result_release(ctx: click.Context, database: Database, result_id: str) -> None:
    """Release a verified result whose run is complete."""
    released = ResultRepository(database).release_result(
        actor=ctx.obj["actor"], result_id=result_id
    )
    _report(ctx, released)


@result.command("import")
@click.argument("source", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.pass_context
@with_json
@handle_errors
def result_import(ctx: click.Context, source: Path) -> None:
    """Enter results from an instrument export, reporting rows it refuses."""
    import_from_file(ctx, source, import_results)


@result.command("export")
@click.option("--sample", "sample_code", required=True, help="Code of the sample to export.")
@click.option(
    "--to",
    "target",
    default=None,
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write the file here instead of printing it.",
)
@click.pass_context
@handle_errors
@with_database(write=False)
def result_export(
    _ctx: click.Context, database: Database, sample_code: str, target: Path | None
) -> None:
    """Export one sample's results as a delimited file."""
    rows = sample_results(database, sample_code=sample_code)
    text = as_csv(rows, RESULT_COLUMNS)
    if target is None:
        click.echo(text, nl=False)
        return
    target.write_text(text, encoding="utf-8")
    click.echo(f"wrote {len(rows)} rows to {target}")


@result.command("history")
@click.argument("result_id")
@command_scope(write=False)
def result_history(ctx: click.Context, database: Database, result_id: str) -> None:
    """Every recorded change to one result, oldest first."""
    entries = AuditLog(database).for_entity("result", result_id)
    rows = [
        {
            "at": entry.at,
            "actor": entry.actor,
            "action": entry.action,
            "after": "" if entry.after is None else str(entry.after),
        }
        for entry in entries
    ]
    emit_table(ctx, rows, ("at", "actor", "action", "after"), empty="no history for this result")


@result.command("pending")
@click.option(
    "--stage",
    default=None,
    type=click.Choice(["draft", "verified", "amended"]),
    help="Only results in this stage.",
)
@command_scope(write=False)
def result_pending(ctx: click.Context, database: Database, stage: str | None) -> None:
    """Results that are not released yet, and what is holding each one up."""
    rows = pending_results(database, stage=stage)
    emit_table(
        ctx,
        rows,
        ("sample", "analyte", "value", "status", "entered_by", "run", "blocked_by"),
        empty="nothing is waiting to be released",
    )
