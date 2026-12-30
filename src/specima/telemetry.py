"""Error tracking: a real crash reporter, and a local record that outlives it.

The CLI has one crash handler, and this module is what that handler calls. Every
unexpected exception is written to a local JSON-lines log first, because an
installation with no collector must not be an installation that loses its
failures. When ``SPECIMA_SENTRY_DSN`` names a project, the same exception is also
sent to Sentry, tagged with the command that was running.

The DSN is read at runtime, never compiled in: the same image runs in a
laboratory with no network and in one that reports to a collector.
"""

import json
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final

import sentry_sdk

from specima import __version__

DSN_ENV: Final[str] = "SPECIMA_SENTRY_DSN"
ERROR_LOG_ENV: Final[str] = "SPECIMA_ERROR_LOG"
ENVIRONMENT_ENV: Final[str] = "SPECIMA_ENV"

SECRET_KEYS: Final[frozenset[str]] = frozenset(
    {"password", "passwd", "token", "api_key", "apikey", "authorization", "cookie", "dsn", "secret"}
)

MAXIMUM_TRACEBACK: Final[int] = 4000


class _State:
    """Whether a collector is configured for this process."""

    enabled = False


_STATE = _State()


def error_log_path() -> Path:
    """Where the local record lives: the override, or the user's state directory."""
    override = os.environ.get(ERROR_LOG_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    state_home = os.environ.get("XDG_STATE_HOME", "").strip()
    base = Path(state_home).expanduser() if state_home else Path.home() / ".local" / "state"
    return base / "specima" / "errors.jsonl"


def init_error_tracking(dsn: str | None = None) -> bool:
    """Start the collector if a DSN is configured. Returns whether it started.

    Called once from the CLI entry point. Without a DSN nothing is sent and the
    local log stays the only record, which is a supported way to run.
    """
    resolved = (os.environ.get(DSN_ENV, "") if dsn is None else dsn).strip()
    if not resolved:
        _STATE.enabled = False
        return False
    sentry_sdk.init(
        dsn=resolved,
        release=f"specima@{__version__}",
        environment=os.environ.get(ENVIRONMENT_ENV, "production").strip() or "production",
        traces_sample_rate=0.0,
        send_default_pii=False,
        before_send=scrub_event,
    )
    _STATE.enabled = True
    return True


def tracking_enabled() -> bool:
    """Whether a collector is configured for this process."""
    return _STATE.enabled


def scrub_event(event: Any, _hint: dict[str, Any]) -> Any:
    """Drop anything that looks like a credential before an event leaves.

    A crash carries whatever was on the stack: an invoice export path, a client
    name, and sometimes a connection string. Sentry should get the failure, not
    the laboratory's secrets.
    """
    for section in ("extra", "contexts", "tags"):
        values = event.get(section)
        if not isinstance(values, dict):
            continue
        for key in [key for key in values if str(key).lower() in SECRET_KEYS]:
            values[key] = "[redacted]"
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("cookies", None)
        request.pop("data", None)
    return event


def record_error(error: BaseException, *, command: str) -> Path:
    """Append one failure to the local log and return the file it went to."""
    path = error_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    formatted = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": command,
        "kind": type(error).__name__,
        "message": str(error),
        "traceback": formatted[-MAXIMUM_TRACEBACK:],
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return path


def report_exception(error: BaseException, *, command: str) -> Path:
    """Record the failure locally, then send it if a collector is configured."""
    path = record_error(error, command=command)
    if _STATE.enabled:
        with sentry_sdk.isolation_scope() as scope:
            scope.set_tag("specima.command", command)
            scope.set_tag("specima.version", __version__)
            sentry_sdk.capture_exception(error)
    return path
