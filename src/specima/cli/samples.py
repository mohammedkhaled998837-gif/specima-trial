"""Sample commands: registration, receipt, custody, import and disposal."""

from pathlib import Path

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import (
    command_scope,
    emit_record,
    emit_table,
    out_option,
    require_found,
)
from specima.store.clients import ClientRepository
from specima.store.custody import CustodyRepository
from specima.store.db import Database
from specima.store.sample_timeline import sample_timeline
from specima.store.samples import SampleRepository


@click.group()
def sample() -> None:
    """Samples: registration, receipt and custody."""


@sample.command("register")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--code", required=True, help="Laboratory sample code, e.g. NW-2026-0001.")
@click.option(
    "--matrix",
    required=True,
    type=click.Choice(
        [
            "drinking_water",
            "surface_water",
            "groundwater",
            "wastewater",
            "soil",
            "sludge",
            "air",
            "waste",
        ]
    ),
)
@click.option("--collected-at", required=True, help="ISO 8601 instant with offset.")
@click.option("--notes", default=None, help="Free-text note kept with the sample.")
@command_scope(write=True)
def sample_register(
    ctx: click.Context,
    database: Database,
    client_code: str,
    code: str,
    matrix: str,
    collected_at: str,
    notes: str | None,
) -> None:
    """Register a sample the client has collected."""
    clients = ClientRepository(database)
    found = require_found(
        clients.by_code(client_code.strip().upper()),
        "no such client",
        code=client_code,
    )
    with database.transaction():
        created = SampleRepository(database).register(
            actor=ctx.obj["actor"],
            client_id=found.id,
            code=code,
            matrix=matrix,
            collected_at=collected_at,
            notes=notes,
        )
    text = pair_lines(
        [
            ("id", created.id),
            ("code", created.code),
            ("matrix", created.matrix),
            ("collected", created.collected_at),
            ("status", created.status),
        ]
    )
    emit_for(ctx, created.as_dict(), text=text)


@sample.command("receive")
@click.argument("code")
@click.option("--received-at", required=True, help="ISO 8601 instant with offset.")
@click.option(
    "--temperature", "temperature_c", required=True, help="Temperature on receipt, in Celsius."
)
@click.option(
    "--sealed/--unsealed", default=True, show_default=True, help="Whether the seal was intact."
)
@click.option("--volume-ml", default=None, type=int, help="Volume received, in millilitres.")
@click.option("--hold-hours", required=True, type=int, help="Hold time for the ordered tests.")
@command_scope(write=True)
def sample_receive(
    ctx: click.Context,
    database: Database,
    code: str,
    received_at: str,
    temperature_c: str,
    sealed: bool,
    volume_ml: int | None,
    hold_hours: int,
) -> None:
    """Record the counter's intake decision for a registered sample."""
    samples = SampleRepository(database)
    found = samples.by_code_or_fail(code)
    with database.transaction():
        decision = samples.receive(
            actor=ctx.obj["actor"],
            sample_id=found.id,
            received_at=received_at,
            temperature_c=temperature_c,
            sealed=sealed,
            volume_ml=volume_ml,
            hold_hours=hold_hours,
        )
    after = samples.get(found.id)
    payload = {
        "sample": after.as_dict(),
        "accepted": decision.accepted,
        "reasons": [reason.value for reason in decision.reasons],
    }
    text = pair_lines(
        [
            ("sample", after.code),
            ("status", after.status),
            ("received", after.received_at),
            ("decision", decision.summary),
        ]
    )
    emit_for(ctx, payload, text=text)


@sample.command("list")
@click.option("--status", default=None, help="Only samples in this status.")
@click.option("--client", "client_code", default=None, help="Only this client's samples.")
@click.option("--matrix", "matrix", default=None, help="Only samples of this matrix.")
@command_scope(write=False)
def sample_list(
    ctx: click.Context,
    database: Database,
    status: str | None,
    client_code: str | None,
    matrix: str | None,
) -> None:
    """List samples, optionally for one client, one status and one matrix."""
    client_id = None
    if client_code is not None:
        found = require_found(
            ClientRepository(database).by_code(client_code.strip().upper()),
            "no such client",
            code=client_code,
        )
        client_id = found.id
    samples = SampleRepository(database).list(status=status, client_id=client_id, matrix=matrix)
    rows = [
        {
            "code": item.code,
            "matrix": item.matrix,
            "collected": item.collected_at,
            "status": item.status,
        }
        for item in samples
    ]
    emit_for(
        ctx,
        [item.as_dict() for item in samples],
        text=table(rows, ["code", "matrix", "collected", "status"], empty="no samples"),
    )


@sample.command("show")
@click.argument("code")
@command_scope(write=False)
def sample_show(ctx: click.Context, database: Database, code: str) -> None:
    """Show one sample with its custody trail."""
    samples = SampleRepository(database)
    found = samples.by_code_or_fail(code)
    custody = CustodyRepository(database).custody_for(found.id)
    payload = found.as_dict()
    payload["custody"] = [
        {"at": event.at, "action": event.action, "actor": event.actor, "note": event.note}
        for event in custody
    ]
    lines = pair_lines(
        [
            ("id", found.id),
            ("code", found.code),
            ("matrix", found.matrix),
            ("collected", found.collected_at),
            ("received", found.received_at),
            ("temperature", found.temperature_c),
            ("status", found.status),
            ("rejection", found.rejection_reason),
            ("notes", found.notes),
        ]
    )
    custody_text = table(
        [
            {"at": event.at, "action": event.action, "actor": event.actor, "note": event.note or ""}
            for event in custody
        ],
        ["at", "action", "actor", "note"],
        empty="no custody events",
    )
    emit_for(ctx, payload, text=f"{lines}\n\ncustody:\n{custody_text}")


@sample.command("assign-site")
@click.argument("code")
@click.option("--site", "site_code", required=True, help="Code of the monitoring site.")
@command_scope(write=True)
def sample_assign_site(ctx: click.Context, database: Database, code: str, site_code: str) -> None:
    """Attach a monitoring site to a sample that arrived without one."""
    found = require_found(
        SampleRepository(database).by_code(code), "unknown sample code", sample=code
    )
    updated = SampleRepository(database).assign_site(
        actor=ctx.obj["actor"], sample_id=found.id, site_code=site_code
    )
    emit_record(ctx, updated, "code", "site_id", "status")


TIMELINE_COLUMNS = ("at", "kind", "what", "actor", "detail")


@sample.command("timeline")
@click.argument("code")
@out_option("Write the events here as a delimited file for the client's file.")
@command_scope(write=False)
def sample_timeline_command(
    ctx: click.Context, database: Database, code: str, target: Path | None
) -> None:
    """Every event in one sample's life, oldest first."""
    rows = sample_timeline(database, code=code)
    emit_table(ctx, rows, TIMELINE_COLUMNS, target=target, empty="nothing happened to this sample")
