"""The work counters: bumped with the work, rendered for a scraper.

Two properties are under test. A counter moves inside the transaction that does
the work, so a failure leaves no number behind. And the exposition is the plain
text format a scraper reads, with a `# HELP` line for every counter that exists.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from click.testing import CliRunner

from specima import __version__
from specima.cli.main import main
from specima.clock import FixedClock
from specima.metrics import render, write_exposition
from specima.store.counters import COUNTER_HELP, CounterRepository, bump, snapshot
from specima.store.db import Database
from specima.store.instruments import add_instrument
from specima.store.migrations import apply_migrations

START = datetime(2026, 3, 14, 7, 0, tzinfo=timezone.utc)
CLOCK = FixedClock(START)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    handle = Database(tmp_path / "lab.db", CLOCK).open()
    apply_migrations(handle)
    yield handle
    handle.close()


def test_a_counter_that_never_moved_is_absent(database: Database) -> None:
    assert snapshot(database) == {}


def test_a_bump_returns_the_running_total(database: Database) -> None:
    assert bump(database, "samples_registered") == 1
    assert bump(database, "samples_registered", 4) == 5
    assert snapshot(database) == {"samples_registered": 5}


def test_a_rolled_back_transaction_leaves_no_counter(database: Database) -> None:
    with pytest.raises(RuntimeError, match="batch failed"), database.transaction():
        bump(database, "samples_registered")
        raise RuntimeError("batch failed")
    assert snapshot(database) == {}


def test_an_unknown_counter_is_refused(database: Database) -> None:
    with pytest.raises(KeyError, match="made_up"):
        bump(database, "made_up")


def test_a_counter_never_moves_backwards(database: Database) -> None:
    with pytest.raises(ValueError, match="forward"):
        bump(database, "samples_registered", 0)


def test_registering_an_instrument_counts_it(database: Database) -> None:
    add_instrument(database, actor="nour", code="ic-1", name="Ion chromatograph")
    assert snapshot(database) == {"instruments_registered": 1}


def test_the_repository_offers_the_same_two_calls(database: Database) -> None:
    counters = CounterRepository(database)
    counters.bump("invoices_issued", 3)
    assert counters.snapshot() == {"invoices_issued": 3}


def test_the_exposition_names_each_counter_and_its_type() -> None:
    text = render({"samples_registered": 7}, version=__version__)
    assert "# HELP specima_samples_registered Samples registered for a client." in text
    assert "# TYPE specima_samples_registered counter" in text
    assert "specima_samples_registered 7" in text
    assert text.endswith("\n")


def test_the_exposition_reports_the_running_release() -> None:
    text = render({}, version="9.9.9")
    assert 'specima_build_info{version="9.9.9"} 1' in text
    assert "# TYPE specima_build_info gauge" in text


def test_every_declared_counter_has_a_help_line() -> None:
    text = render(dict.fromkeys(COUNTER_HELP, 1), version=__version__)
    for name in COUNTER_HELP:
        assert f"# HELP specima_{name} " in text


def test_the_file_is_replaced_whole(tmp_path: Path) -> None:
    target = tmp_path / "specima.prom"
    write_exposition(target, render({"samples_registered": 2}, version=__version__))
    write_exposition(target, render({"samples_registered": 3}, version=__version__))
    assert target.read_text(encoding="utf-8").count("# TYPE") == 2
    assert "specima_samples_registered 3" in target.read_text(encoding="utf-8")
    assert [item.name for item in tmp_path.iterdir()] == [target.name]


def test_the_command_prints_what_the_work_counted(tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    runner = CliRunner()
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    added = runner.invoke(
        main,
        [
            "--db",
            str(db_path),
            "instrument",
            "add",
            "--code",
            "ic-1",
            "--name",
            "Ion chromatograph",
        ],
    )
    assert added.exit_code == 0, added.output
    result = runner.invoke(main, ["--db", str(db_path), "metrics"])
    assert result.exit_code == 0, result.output
    assert "specima_instruments_registered 1" in result.output
    assert f'specima_build_info{{version="{__version__}"}} 1' in result.output


def test_the_command_writes_the_file_a_collector_reads(tmp_path: Path) -> None:
    db_path = tmp_path / "lab.db"
    target = tmp_path / "textfile" / "specima.prom"
    target.parent.mkdir()
    runner = CliRunner()
    assert runner.invoke(main, ["--db", str(db_path), "db", "init"]).exit_code == 0
    result = runner.invoke(main, ["--db", str(db_path), "metrics", "--output", str(target)])
    assert result.exit_code == 0, result.output
    assert "specima_build_info" in target.read_text(encoding="utf-8")


def test_the_command_refuses_an_uninitialised_database(tmp_path: Path) -> None:
    result = CliRunner().invoke(main, ["--db", str(tmp_path / "empty.db"), "metrics"])
    assert result.exit_code == 2
    assert "db init" in result.output
