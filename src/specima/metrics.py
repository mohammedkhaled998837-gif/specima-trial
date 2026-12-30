"""The Prometheus text exposition of the work counters.

A laboratory that already runs a monitoring agent does not need a second one: the
agent scrapes this text, or reads the file this text is written to, and the
counters land in the same dashboard as everything else. The format is the plain
text exposition format (version 0.0.4), which is what every scraper reads.

Nothing here counts anything. It renders the rows the work already committed.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Final

from specima.store.counters import COUNTER_HELP

PREFIX: Final[str] = "specima_"
CONTENT_TYPE: Final[str] = "text/plain; version=0.0.4; charset=utf-8"


def render(counters: Mapping[str, int], *, version: str) -> str:
    """Render the counters as one exposition document, ending in a newline."""
    lines = [
        "# HELP specima_build_info The Specima release this database was read with.",
        "# TYPE specima_build_info gauge",
        f'specima_build_info{{version="{version}"}} 1',
    ]
    for name in sorted(counters):
        metric = f"{PREFIX}{name}"
        lines.append(f"# HELP {metric} {COUNTER_HELP.get(name, f'Work counter {name}.')}")
        lines.append(f"# TYPE {metric} counter")
        lines.append(f"{metric} {counters[name]}")
    return "\n".join(lines) + "\n"


def write_exposition(path: Path, text: str) -> None:
    """Write the exposition where a textfile collector will read it.

    A collector reads the file whenever it likes, so it must never see half a
    document: the text goes to a temporary file next to the target and is renamed
    into place, which is atomic on every filesystem this runs on.
    """
    target = Path(str(path))
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(target)
