"""The requeue-reasons command answers on screen and in a file."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from lab_setup import CLIENT, METHOD_ANALYTE, START
from specima.cli.main import main
from specima.clock import FixedClock, format_instant
from specima.ids import new_id
from specima.store.db import Database
from specima.store.reasons import requeue_reasons

NOW = format_instant(START)
CLOCK = FixedClock(START)


def _run(database: Database, *args: str):  # type: ignore[no-untyped-def]
    return CliRunner().invoke(main, ["--db", str(database.path), *args])


def test_the_requeue_report_answers_on_screen(database: Database) -> None:
    result = _run(
        database, "report", "requeue-reasons", "--from", "2026-10-01", "--to", "2026-10-31"
    )
    assert result.exit_code == 0
    assert "nothing was requeued" in result.output


def test_a_requeue_shows_its_reason_and_share(database: Database) -> None:
    sample = new_id("smp", clock=CLOCK, random_source=lambda _: b"s" * 10)
    database.execute(
        """
        INSERT INTO samples (
            id, code, client_id, matrix, collected_at, received_at, sealed, status,
            created_at, updated_at
        ) VALUES (?, 'S-RQ', ?, 'soil', '2026-10-01', '2026-10-01', 1, 'received', ?, ?)
        """,
        (sample, CLIENT, NOW, NOW),
    )
    test = new_id("tst", clock=CLOCK, random_source=lambda _: b"t" * 10)
    database.execute(
        """
        INSERT INTO sample_tests (
            id, sample_id, method_analyte_id, status, ordered_at, due_at, price_cents, rush
        ) VALUES (?, ?, ?, 'scheduled', '2026-10-02T09:00:00Z', '2026-10-09', 7000, 0)
        """,
        (test, sample, METHOD_ANALYTE),
    )
    database.execute(
        """
        INSERT INTO audit_entries (id, at, actor, action, entity_type, entity_id, before_json,
                                   after_json)
        VALUES (?, '2026-10-11T09:00:00Z', 'nour', 'test.requeue', 'sample_test', ?, NULL,
                '{"reason": "instrument down"}')
        """,
        (new_id("aud", clock=CLOCK), test),
    )
    rows = requeue_reasons(database, since="2026-10-01", until="2026-10-31")
    assert rows == [
        {
            "month": "2026-10",
            "reason": "instrument down",
            "tests": 1,
            "requeued_cents": 7000,
            "share_bp": 10_000,
        }
    ]


def test_the_requeue_report_writes_a_file(database: Database, tmp_path: Path) -> None:
    target = tmp_path / "requeues.csv"
    result = _run(
        database,
        "report",
        "requeue-reasons",
        "--from",
        "2026-10-01",
        "--to",
        "2026-10-31",
        "--out",
        str(target),
    )
    assert result.exit_code == 0
    assert target.exists()
