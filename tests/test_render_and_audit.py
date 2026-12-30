"""Renderers refuse to print nothing, and the audit log reads back."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from specima.cli.render import emit, pair_lines, table
from specima.clock import FixedClock
from specima.errors import InputError
from specima.store.audit import AuditLog
from specima.store.db import Database
from specima.store.migrations import apply_migrations

CLOCK = FixedClock(datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc))


def test_emit_needs_text_when_it_is_not_json(capsys: pytest.CaptureFixture[str]) -> None:
    emit({"a": 1}, as_json=True)
    assert '"a": 1' in capsys.readouterr().out
    with pytest.raises(InputError):
        emit({"a": 1}, as_json=False)


def test_tables_and_pairs_render_their_absent_cases() -> None:
    assert table([], ["a"]) == "none"
    rendered = pair_lines([("only", "value"), ("skipped", None)])
    assert rendered.split() == ["only", "value"]


def test_the_audit_log_reads_back_and_bounds_its_limit(tmp_path: Path) -> None:
    database = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(database)
    log = AuditLog(database)
    entry_id = log.record(
        actor="nour", action="client.create", entity_type="client", entity_id="clt_x"
    )
    assert [entry.id for entry in log.for_entity("client", "clt_x")] == [entry_id]
    assert len(log.recent(limit=5)) == 1
    with pytest.raises(InputError):
        log.recent(limit=0)
    database.close()
