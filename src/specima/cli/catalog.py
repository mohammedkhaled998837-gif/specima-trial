"""Catalog commands: analytes, methods and control materials."""

import click

from specima.cli.render import emit_for, pair_lines
from specima.cli.support import (
    command_scope,
    database_scope,
    emit_record,
    emit_table,
    handle_errors,
    with_json,
)
from specima.store.catalog import CatalogRepository
from specima.store.control_materials import ControlMaterialRepository
from specima.store.db import Database
from specima.store.sqlident import count_sql


@click.group()
def catalog() -> None:
    """What the laboratory can measure and what it charges."""


@catalog.command("analyte-add")
@click.option("--code", required=True, help="Short analyte code, e.g. NO3.")
@click.option("--name", required=True, help="Analyte name.")
@click.option("--unit", required=True, help="Reporting unit, e.g. mg/L.")
@click.pass_context
@with_json
@handle_errors
def catalog_analyte_add(ctx: click.Context, code: str, name: str, unit: str) -> None:
    """Add an analyte."""
    with database_scope(ctx) as database, database.transaction():
        analyte = CatalogRepository(database).add_analyte(
            actor=ctx.obj["actor"], code=code, name=name, unit=unit
        )
    emit_record(ctx, analyte, "id", "code", "default_unit")


@catalog.command("method-add")
@click.option("--code", required=True, help="Short method code, e.g. IC-NO3.")
@click.option("--name", required=True, help="Method name.")
@click.option("--technique", required=True, help="Technique, e.g. IC.")
@click.option("--instrument", "instrument_id", default=None, help="Identifier of the instrument.")
@click.pass_context
@with_json
@handle_errors
def catalog_method_add(
    ctx: click.Context, code: str, name: str, technique: str, instrument_id: str | None
) -> None:
    """Add a method."""
    with database_scope(ctx) as database, database.transaction():
        method = CatalogRepository(database).add_method(
            actor=ctx.obj["actor"],
            code=code,
            name=name,
            technique=technique,
            instrument_id=instrument_id,
        )
    emit_record(ctx, method, "id", "code", "technique")


@catalog.command("method-analyte-add")
@click.option("--method", "method_code", required=True, help="Method code.")
@click.option("--analyte", "analyte_code", required=True, help="Analyte code.")
@click.option("--unit", required=True, help="Reporting unit.")
@click.option("--detection-limit", required=True, help="Detection limit, e.g. 0.5.")
@click.option("--reporting-limit", required=True, help="Reporting limit, e.g. 0.5.")
@click.option("--hold-hours", required=True, type=int, help="Hold time in hours.")
@click.option("--price-cents", required=True, type=int, help="Catalog price in cents.")
@click.pass_context
@with_json
@handle_errors
def catalog_method_analyte_add(
    ctx: click.Context,
    method_code: str,
    analyte_code: str,
    unit: str,
    detection_limit: str,
    reporting_limit: str,
    hold_hours: int,
    price_cents: int,
) -> None:
    """Put an analyte on a method with its limits, hold time and price."""
    with database_scope(ctx) as database, database.transaction():
        entry = CatalogRepository(database).add_method_analyte(
            actor=ctx.obj["actor"],
            method_code=method_code,
            analyte_code=analyte_code,
            unit=unit,
            detection_limit=detection_limit,
            reporting_limit=reporting_limit,
            hold_hours=hold_hours,
            price_cents=price_cents,
        )
    emit_record(ctx, entry, "id", "unit", "hold_hours", "price_cents")


@catalog.command("material-add")
@click.option("--code", required=True, help="Material code.")
@click.option("--lot", required=True, help="Lot number.")
@click.option("--level", required=True, type=click.Choice(["low", "normal", "high"]))
@click.option("--method", "method_code", required=True, help="Method code.")
@click.option("--expiry", "expiry_on", required=True, help="Expiry date, YYYY-MM-DD.")
@click.pass_context
@with_json
@handle_errors
def catalog_material_add(
    ctx: click.Context, code: str, lot: str, level: str, method_code: str, expiry_on: str
) -> None:
    """Add a control material."""
    with database_scope(ctx) as database, database.transaction():
        material_id = ControlMaterialRepository(database).add_control_material(
            actor=ctx.obj["actor"],
            code=code,
            lot=lot,
            level=level,
            method_code=method_code,
            expiry_on=expiry_on,
        )
    emit_for(
        ctx,
        {"id": material_id},
        text=pair_lines([("id", material_id)]),
    )


@catalog.command("limits-set")
@click.option("--material", "material_code", required=True, help="Material code.")
@click.option(
    "--method-analyte", "method_analyte_id", required=True, help="Method analyte identifier."
)
@click.option("--mean", required=True, help="Control mean.")
@click.option("--sd", required=True, help="Control standard deviation.")
@click.option("--from", "effective_from", required=True, help="Effective date, YYYY-MM-DD.")
@click.pass_context
@with_json
@handle_errors
def catalog_limits_set(
    ctx: click.Context,
    material_code: str,
    method_analyte_id: str,
    mean: str,
    sd: str,
    effective_from: str,
) -> None:
    """Set the control limits for a material and analyte."""
    with database_scope(ctx) as database, database.transaction():
        limit_id = ControlMaterialRepository(database).set_control_limits(
            actor=ctx.obj["actor"],
            material_code=material_code,
            method_analyte_id=method_analyte_id,
            mean=mean,
            sd=sd,
            effective_from=effective_from,
        )
    emit_for(ctx, {"id": limit_id}, text=pair_lines([("id", limit_id)]))


@catalog.command("show")
@command_scope(write=False)
def catalog_show(ctx: click.Context, database: Database) -> None:
    """Count what the catalog holds."""
    allowed = ("analytes", "methods", "method_analytes", "qc_materials", "control_limits")
    counts = {name: database.scalar(count_sql(name, allowed=allowed)) for name in allowed}
    emit_for(ctx, counts, text=pair_lines(list(counts.items())))


@catalog.command("analytes")
@command_scope(write=False)
def catalog_analytes(ctx: click.Context, database: Database) -> None:
    """List the analytes the laboratory can measure."""
    rows = [item.as_dict() for item in CatalogRepository(database).analytes()]
    emit_table(ctx, rows, ("code", "name", "default_unit"), empty="no analytes registered")


@catalog.command("methods")
@command_scope(write=False)
def catalog_methods(ctx: click.Context, database: Database) -> None:
    """List the methods, with the instrument each one runs on."""
    rows = [item.as_dict() for item in CatalogRepository(database).methods()]
    emit_table(
        ctx,
        rows,
        ("code", "name", "technique", "instrument_id"),
        empty="no methods registered",
    )
