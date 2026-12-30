"""Sample parts: splitting a sample into aliquots, and reading them back.

Its own module because a sample's parts are their own family of commands over
their own store module (`store/aliquots.py`), and because `cli/samples.py` was
past the size a reader holds.
"""

import click

from specima.cli.render import emit_for, table
from specima.cli.support import command_scope, require_found
from specima.store.aliquots import aliquots_for, split_sample
from specima.store.db import Database
from specima.store.samples import SampleRepository


@click.command("split")
@click.argument("code")
@click.option("--parts", required=True, type=int, help="How many aliquots to create (1-20).")
@click.option("--volume-ml", default=None, help="Volume of each part, e.g. 250.")
@command_scope(write=True)
def sample_split(
    ctx: click.Context, database: Database, code: str, parts: int, volume_ml: str | None
) -> None:
    """Split a sample into labelled aliquots for the bench."""
    created = split_sample(
        database, actor=ctx.obj["actor"], sample_code=code, parts=parts, volume_ml=volume_ml
    )
    rows = [
        {"label": item.label, "volume_ml": item.volume_ml or "", "id": item.id} for item in created
    ]
    emit_for(
        ctx,
        [item.as_dict() for item in created],
        text=table(rows, ["label", "volume_ml", "id"]),
    )


@click.command("aliquots")
@click.argument("code")
@command_scope(write=False)
def sample_aliquots(ctx: click.Context, database: Database, code: str) -> None:
    """List the aliquots of one sample."""
    found = require_found(
        SampleRepository(database).by_code(code), "unknown sample code", sample=code
    )
    items = aliquots_for(database, found.id)
    rows = [
        {"label": item.label, "volume_ml": item.volume_ml or "", "created_by": item.created_by}
        for item in items
    ]
    emit_for(
        ctx,
        [item.as_dict() for item in items],
        text=table(rows, ["label", "volume_ml", "created_by"], empty="no aliquots"),
    )
