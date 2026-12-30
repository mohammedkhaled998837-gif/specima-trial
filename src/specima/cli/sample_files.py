"""Sample documents: the manifest that registers many, and the certificate of one.

Both commands move a sample between the laboratory and a file: an import reads a
client's manifest and registers the samples it lists, and a certificate writes the
released results of one sample in the shape a client reads. They attach to the
`sample` group defined beside them.
"""

from pathlib import Path

import click

from specima.cli.render import pair_lines
from specima.cli.samples import sample
from specima.cli.support import (
    command_scope,
    emit_table,
    handle_errors,
    import_from_file,
    with_json,
)
from specima.store.certificate import COLUMNS, sample_certificate
from specima.store.db import Database
from specima.store.importer import import_samples


@sample.command("import")
@click.option(
    "--file",
    "source",
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="CSV manifest of samples to register.",
)
@click.pass_context
@with_json
@handle_errors
def sample_import(ctx: click.Context, source: Path) -> None:
    """Register samples from a client manifest, reporting rows it refuses."""

    import_from_file(ctx, source, import_samples)


@sample.command("certificate")
@click.argument("code")
@click.option(
    "--to",
    "target",
    default=None,
    type=click.Path(dir_okay=False, path_type=Path),
    help="Write the certificate here instead of printing it.",
)
@command_scope(write=False)
def sample_certificate_command(
    ctx: click.Context, database: Database, code: str, target: Path | None
) -> None:
    """Print the certificate of analysis: the released results for one sample."""

    certificate = sample_certificate(database, sample_code=code)
    if target is None:
        click.echo(
            pair_lines(
                [
                    ("sample", certificate["sample"]),
                    ("client", f"{certificate['client']}  {certificate['client_name']}"),
                    ("site", certificate["site"]),
                    ("matrix", certificate["matrix"]),
                    ("collected", certificate["collected_at"]),
                    ("custody", certificate["custody"]),
                ]
            )
        )
        click.echo("")
    emit_table(ctx, certificate["results"], COLUMNS, target=target, empty="no released results")
