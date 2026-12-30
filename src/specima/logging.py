"""Structured logging.

The CLI's answer goes to stdout and its errors go to stderr, so neither is a
log. This module is for the operational record: which command ran, against which
database, how long it took, and what it touched. Records are emitted as JSON so
a laboratory that ships its CLI output to a collector gets one line per event
rather than prose to parse.

Logging is off by default (level ``warning``). ``--verbose`` turns it on for a
single command, and ``--log-json`` keeps the machine-readable shape when a human
is reading the terminal.
"""

import logging
import sys
from typing import Any

import structlog

LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def configure_logging(*, level: str = "warning", json_output: bool = True) -> None:
    """Point structlog at stderr with the chosen level and renderer."""
    if level not in LEVELS:
        raise ValueError(f"unknown log level: {level}")
    renderer: Any = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer(colors=False)
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(LEVELS[level]),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str) -> Any:
    """A bound logger for one module or command."""
    return structlog.get_logger(name)


def log_command(logger: Any, *, command: str, outcome: str, **fields: Any) -> None:
    """Record one command outcome with its facts."""
    logger.info("command", command=command, outcome=outcome, **fields)
