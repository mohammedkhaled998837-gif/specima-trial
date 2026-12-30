"""Run commands: the analytical batches a bench actually runs.

Its own module because runs are their own family over their own store module
(`store/runs.py`, `store/runcontrol.py`), and because `cli/bench.py` was past the
size a reader holds.
"""

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import command_scope, emit_record, emit_table
from specima.store.db import Database
from specima.store.runs import RunRepository


@click.group()
def run() -> None:
    """Analytical runs on an instrument."""


@run.command("create")
@click.option("--method", "method_id", required=True, help="Identifier of the method.")
@click.option("--analyst", required=True, help="Analyst who owns the run.")
@click.option("--instrument", "instrument_id", default=None, help="Identifier of the instrument.")
@command_scope(write=True)
def run_create(
    ctx: click.Context, database: Database, method_id: str, analyst: str, instrument_id: str | None
) -> None:
    """Create a planned run."""
    created = RunRepository(database).create_run(
        actor=ctx.obj["actor"],
        method_id=method_id,
        analyst=analyst,
        instrument_id=instrument_id,
    )
    emit_record(ctx, created, "id", "code", "status")


@run.command("attach")
@click.argument("run_id")
@click.option("--test-id", "test_id", required=True, help="Identifier of the ordered test.")
@click.option("--position", required=True, type=int, help="Position in the run.")
@click.option("--dilution", default=1, show_default=True, type=int, help="Dilution factor.")
@command_scope(write=True)
def run_attach(
    ctx: click.Context, database: Database, run_id: str, test_id: str, position: int, dilution: int
) -> None:
    """Attach an ordered test to a planned run."""
    RunRepository(database).attach_test(
        actor=ctx.obj["actor"],
        run_id=run_id,
        test_id=test_id,
        position=position,
        dilution_factor=dilution,
    )
    emit_for(ctx, {"run_id": run_id, "test_id": test_id}, text="attached")


@run.command("start")
@click.argument("run_id")
@command_scope(write=True)
def run_start(ctx: click.Context, database: Database, run_id: str) -> None:
    """Start a planned run."""
    started = RunRepository(database).start_run(actor=ctx.obj["actor"], run_id=run_id)
    emit_record(ctx, started, "code", "status")


@run.command("control")
@click.argument("run_id")
@click.option(
    "--material", "qc_material_id", required=True, help="Identifier of the control material."
)
@click.option(
    "--method-analyte", "method_analyte_id", required=True, help="Identifier of the method analyte."
)
@click.option("--value", required=True, help="Control value as read.")
@command_scope(write=True)
def run_control(
    ctx: click.Context,
    database: Database,
    run_id: str,
    qc_material_id: str,
    method_analyte_id: str,
    value: str,
) -> None:
    """Record a control result against a running run."""
    judgement = RunRepository(database).record_control(
        actor=ctx.obj["actor"],
        run_id=run_id,
        qc_material_id=qc_material_id,
        method_analyte_id=method_analyte_id,
        value=value,
    )
    emit_for(
        ctx,
        judgement,
        text=pair_lines(
            [("verdict", judgement["verdict"]), ("rule", judgement["rule"]), ("z", judgement["z"])]
        ),
    )


@run.command("complete")
@click.argument("run_id")
@command_scope(write=True)
def run_complete(ctx: click.Context, database: Database, run_id: str) -> None:
    """Complete a running run, if its controls allow it."""
    completed = RunRepository(database).complete_run(actor=ctx.obj["actor"], run_id=run_id)
    emit_record(ctx, completed, "code", "status")


@run.command("abort")
@click.argument("run_id")
@click.option("--reason", required=True, help="Why the run was abandoned.")
@command_scope(write=True)
def run_abort(ctx: click.Context, database: Database, run_id: str, reason: str) -> None:
    """Abandon a run, keeping it and its controls in the record."""
    abandoned = RunRepository(database).abort_run(
        actor=ctx.obj["actor"], run_id=run_id, reason=reason
    )
    emit_record(ctx, abandoned, "id", "status")


@run.command("list")
@click.option("--status", default=None, help="Only runs in this state.")
@command_scope(write=False)
def run_list(ctx: click.Context, database: Database, status: str | None) -> None:
    """List runs, newest first."""
    rows = [item.as_dict() for item in RunRepository(database).list_runs(status=status)]
    emit_table(
        ctx,
        rows,
        ("code", "status", "analyst", "instrument_id", "started_at", "completed_at"),
        empty="no runs",
    )
