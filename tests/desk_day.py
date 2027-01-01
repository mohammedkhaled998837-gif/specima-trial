"""A repeatable start for commands that normally use the office clock."""

import sys
from datetime import date, datetime, timedelta, timezone
from time import monotonic

import pytest

from specima.clock import SystemClock

OPENING = datetime(2026, 12, 30, 9, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def desk_day(monkeypatch: pytest.MonkeyPatch) -> None:
    start = monotonic()

    class DeskClock(SystemClock):
        def now(self) -> datetime:
            return OPENING + timedelta(seconds=monotonic() - start)

        def today(self) -> date:
            return self.now().astimezone(self.tz).date()

    for module in ("specima.cli.main", "specima.cli.support"):
        if module in sys.modules:
            monkeypatch.setattr(sys.modules[module], "SystemClock", DeskClock)
