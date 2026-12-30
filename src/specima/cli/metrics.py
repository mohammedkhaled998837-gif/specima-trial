"""The metrics command: the work counters as a monitoring agent reads them.

The counters are bumped by the commands that do the work, so this command only
renders what is already committed. Two consumers, one format: a scraper that
runs the command, or a textfile collector that reads the file ``--output``
writes.
"""

from pathlib import Path

import click

from specima import __version__
from specima.cli.support import command_scope
from specima.metrics import render, write_exposition
from specima.store.counters import snapshot
from specima.store.db import Database


@click.command("metrics")
@click.option(
    "--output",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Write the exposition to this file for a textfile collector instead of the terminal.",
)
@command_scope(write=False)
def metrics(_ctx: click.Context, database: Database, output: Path | None) -> None:
    """Print the work counters in the Prometheus text exposition format."""
    text = render(snapshot(database), version=__version__)
    if output is None:
        click.echo(text, nl=False)
        return
    write_exposition(output, text)
    click.echo(f"wrote {output}", err=True)


__all__ = ["metrics"]
