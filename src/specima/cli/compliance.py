"""Site, permit-limit and compliance commands."""

import click

from specima.cli.render import emit_for, pair_lines, table
from specima.cli.support import (
    command_scope,
    require_found,
)
from specima.store.clients import ClientRepository
from specima.store.compliance import (
    evaluate_sample,
)
from specima.store.db import Database
from specima.store.samples import SampleRepository
from specima.store.sites import (
    SITE_MATRICES,
    add_permit_limit,
    add_site,
    list_sites,
    site_by_id,
    site_limits,
)


@click.group()
def site() -> None:
    """Monitoring sites and the permit limits that apply to them."""


@site.command("add")
@click.option("--client", "client_code", required=True, help="Account code of the client.")
@click.option("--code", required=True, help="Site code, unique per client.")
@click.option("--name", required=True, help="Site name.")
@click.option("--matrix", required=True, type=click.Choice(list(SITE_MATRICES)))
@command_scope(write=True)
def site_add(
    ctx: click.Context, database: Database, client_code: str, code: str, name: str, matrix: str
) -> None:
    """Register a monitoring site."""
    client = require_found(
        ClientRepository(database).by_code_or_fail(client_code),
        "no such client",
        code=client_code,
    )
    with database.transaction():
        site_id = add_site(
            database,
            actor=ctx.obj["actor"],
            client_id=client.id,
            code=code,
            name=name,
            matrix=matrix,
        )
    emit_for(ctx, {"id": site_id}, text=pair_lines([("id", site_id)]))


@site.command("limit")
@click.option("--site", "site_id", required=True, help="Identifier of the site.")
@click.option("--analyte", "analyte_code", required=True, help="Analyte code.")
@click.option("--comparison", required=True, type=click.Choice(["max", "min", "range"]))
@click.option("--unit", required=True, help="Unit of the limit, e.g. mg/L.")
@click.option("--from", "effective_from", required=True, help="Date the limit applies from.")
@click.option("--lower", default=None, help="Lower bound for a floor or a band.")
@click.option("--upper", default=None, help="Upper bound for a ceiling or a band.")
@command_scope(write=True)
def site_limit(
    ctx: click.Context,
    database: Database,
    site_id: str,
    analyte_code: str,
    comparison: str,
    unit: str,
    effective_from: str,
    lower: str | None,
    upper: str | None,
) -> None:
    """Record a permit limit for a site and analyte."""
    limit_id = add_permit_limit(
        database,
        actor=ctx.obj["actor"],
        site_id=site_id,
        analyte_code=analyte_code,
        comparison=comparison,
        unit=unit,
        effective_from=effective_from,
        lower=lower,
        upper=upper,
    )
    emit_for(ctx, {"id": limit_id}, text=pair_lines([("id", limit_id)]))


@site.command("list")
@click.option("--client", "client_code", default=None, help="Only this client's sites.")
@command_scope(write=False)
def site_list(ctx: click.Context, database: Database, client_code: str | None) -> None:
    """List monitoring sites and how many permit limits each carries."""
    client_id = None
    if client_code is not None:
        client_id = ClientRepository(database).by_code_or_fail(client_code).id
    rows = list_sites(database, client_id=client_id)
    emit_for(
        ctx,
        rows,
        text=table(rows, ["client", "code", "name", "matrix", "limits"], empty="no sites"),
    )


@site.command("show")
@click.option("--site", "site_id", required=True, help="Identifier of the site.")
@command_scope(write=False)
def site_show(ctx: click.Context, database: Database, site_id: str) -> None:
    """Show one site and the permit limits recorded against it."""
    found = site_by_id(database, site_id=site_id)
    limits = site_limits(database, site_id=site_id)
    text = pair_lines(
        [
            ("site", f"{found['code']} {found['name']}"),
            ("client", f"{found['client']} {found['client_name']}"),
            ("matrix", found["matrix"]),
            ("limits", len(limits)),
        ]
    )
    if limits:
        text += "\n" + table(
            limits,
            ["analyte", "comparison", "lower_value", "upper_value", "unit", "effective_from"],
            empty="no limits",
        )
    emit_for(ctx, {"site": found, "limits": limits}, text=text)


@site.command("compliance")
@click.argument("sample_code")
@command_scope(write=False)
def site_compliance(ctx: click.Context, database: Database, sample_code: str) -> None:
    """Judge a sample's released results against its site's limits."""
    sample = require_found(
        SampleRepository(database).by_code(sample_code.strip().upper()),
        "no such sample",
        code=sample_code,
    )
    verdicts = evaluate_sample(database, sample.id)
    payload = [verdict.as_dict() for verdict in verdicts]
    failures = sum(1 for verdict in verdicts if verdict.is_failure)
    rows = [
        {
            "analyte": item.analyte_code,
            "value": f"{item.value} {item.unit}",
            "limit": item.limit_text,
            "verdict": item.verdict,
        }
        for item in verdicts
    ]
    text = table(rows, ["analyte", "value", "limit", "verdict"], empty="nothing released yet")
    if failures:
        text += f"\n{failures} exceedance(s)"
        emit_for(ctx, payload, text=text)
        raise SystemExit(1)
    emit_for(ctx, payload, text=text)
