"""Instrument commands: register, calibrate and inspect."""

import click

from specima.cli.render import emit_for, table
from specima.cli.support import command_scope, emit_record, emit_table
from specima.money import parse_cents
from specima.store.calibration import calibration_due, record_calibration
from specima.store.db import Database
from specima.store.instruments import (
    Instrument,
    add_instrument,
    by_code,
    history,
    list_instruments,
    record_maintenance,
    return_to_service,
)
from specima.store.maintenance import windows_for


@click.group()
def instrument() -> None:
    """Instruments and the calibration that lets them run."""


def _report_state(ctx: click.Context, updated: Instrument) -> None:
    """Emit the instrument after a state change: its code and where it now stands."""
    emit_record(ctx, updated, "code", "status", "calibrated_at", "calibration_due_on")


@instrument.command("add")
@click.option("--code", required=True, help="Short instrument code, e.g. IC-1.")
@click.option("--name", required=True, help="What the instrument is.")
@click.option("--serial", default=None, help="Manufacturer serial number.")
@command_scope(write=True)
def instrument_add(
    ctx: click.Context, database: Database, code: str, name: str, serial: str | None
) -> None:
    """Register an instrument."""
    created = add_instrument(database, actor=ctx.obj["actor"], code=code, name=name, serial=serial)
    emit_record(ctx, created, "id", "code", "name")


@instrument.command("calibrate")
@click.option("--code", required=True, help="Code of the instrument that was calibrated.")
@click.option("--on", "calibrated_on", required=True, help="Day the calibration was done.")
@click.option("--due", "due_on", required=True, help="Day the calibration falls due.")
@command_scope(write=True)
def instrument_calibrate(
    ctx: click.Context, database: Database, code: str, calibrated_on: str, due_on: str
) -> None:
    """Record a calibration certificate."""
    updated = record_calibration(
        database,
        actor=ctx.obj["actor"],
        code=code,
        calibrated_on=calibrated_on,
        due_on=due_on,
    )
    _report_state(ctx, updated)


@instrument.command("show")
@click.argument("code")
@command_scope(write=False)
def instrument_show(ctx: click.Context, database: Database, code: str) -> None:
    """Show one instrument and its calibration state."""
    found = by_code(database, code)
    emit_record(
        ctx, found, "code", "name", "serial", "status", "calibrated_at", "calibration_due_on"
    )


@instrument.command("maintenance")
@click.option("--code", required=True, help="Code of the instrument going out of service.")
@click.option("--reason", required=True, help="Why it is out of service.")
@click.option("--note", default=None, help="Free-text note kept with the maintenance entry.")
@click.option("--started-on", default=None, help="Day it went out of service, YYYY-MM-DD.")
@click.option("--cost", "cost", default="0.00", help="What the work costs, e.g. 250.00.")
@click.option("--vendor", default=None, help="Who did the work.")
@command_scope(write=True)
def instrument_maintenance(
    ctx: click.Context,
    database: Database,
    code: str,
    reason: str,
    note: str | None,
    started_on: str | None,
    cost: str,
    vendor: str | None,
) -> None:
    """Take an instrument out of service for maintenance."""
    updated = record_maintenance(
        database,
        actor=ctx.obj["actor"],
        code=code,
        reason=reason,
        note=note,
        started_on=started_on,
        cost_cents=parse_cents(cost),
        vendor=vendor,
    )
    _report_state(ctx, updated)


@instrument.command("windows")
@click.option("--code", required=True, help="Code of the instrument.")
@command_scope(write=False)
def instrument_windows(ctx: click.Context, database: Database, code: str) -> None:
    """List the maintenance windows recorded for one instrument."""
    rows = windows_for(database, code=code)
    emit_table(
        ctx,
        rows,
        ("started_on", "ended_on", "reason", "cost_cents", "vendor"),
        empty="no maintenance recorded for this instrument",
    )


@instrument.command("service")
@click.option("--code", required=True, help="Code of the instrument returning to service.")
@click.option("--ended-on", default=None, help="Day it came back, YYYY-MM-DD; default today.")
@command_scope(write=True)
def instrument_service(
    ctx: click.Context, database: Database, code: str, ended_on: str | None
) -> None:
    """Put a maintained instrument back into service."""
    updated = return_to_service(database, actor=ctx.obj["actor"], code=code, ended_on=ended_on)
    _report_state(ctx, updated)


@instrument.command("history")
@click.argument("code")
@command_scope(write=False)
def instrument_history(ctx: click.Context, database: Database, code: str) -> None:
    """Every recorded change to one instrument, oldest first."""
    entries = history(database, code)
    payload = [entry.as_dict() for entry in entries]
    rows = [
        {
            "at": entry.at,
            "actor": entry.actor,
            "action": entry.action,
            "after": "" if entry.after is None else str(entry.after),
        }
        for entry in entries
    ]
    emit_for(
        ctx,
        payload,
        text=table(rows, ["at", "actor", "action", "after"], empty="no history"),
    )


INSTRUMENT_COLUMNS = ("code", "name", "status", "calibrated_at", "calibration_due_on")


@instrument.command("list")
@click.option("--status", default=None, help="Only instruments in this state.")
@command_scope(write=False)
def instrument_list(ctx: click.Context, database: Database, status: str | None) -> None:
    """List instruments with their calibration state."""
    found = list_instruments(database, status=status)
    rows = [item.as_dict() for item in found]
    emit_table(ctx, rows, INSTRUMENT_COLUMNS, empty="no instruments registered")


@instrument.command("due")
@click.option("--on", "on", required=True, help="Day to judge the certificates on, YYYY-MM-DD.")
@click.option("--within", "within_days", default=30, show_default=True, help="Days ahead to look.")
@command_scope(write=False)
def instrument_due(ctx: click.Context, database: Database, on: str, within_days: int) -> None:
    """Instruments whose calibration has lapsed or lapses inside the window."""
    rows = calibration_due(database, on=on, within_days=within_days)
    emit_table(
        ctx,
        rows,
        ("code", "name", "status", "calibrated_at", "due_on", "days_left", "state"),
        empty="every instrument is calibrated beyond the window",
    )
