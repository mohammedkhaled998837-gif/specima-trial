"""`report method-readiness` from the command line: the gaps, the file and the footer."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from lab_setup import ANALYTE
from specima.cli.main import main
from specima.store.db import Database


def _bare_method(database: Database) -> str:
    database.execute(
        """
        INSERT INTO methods (id, code, name, technique, instrument_id, created_at)
        VALUES ('mth-bare', 'M-BARE', 'Bare method', 'spectrometry', NULL,
                '2026-03-01T08:00:00Z')
        """
    )
    database.execute(
        """
        INSERT INTO method_analytes (id, method_id, analyte_id, unit, detection_limit,
                                     reporting_limit, hold_hours, price_cents, created_at)
        VALUES ('ma-bare', 'mth-bare', ?, 'mg/L', '0.01', '0.05', 48, 0, '2026-03-01T08:00:00Z')
        """,
        (ANALYTE,),
    )
    return str(database.path)


def test_the_report_opens_on_the_method_with_gaps(database: Database) -> None:
    db_path = _bare_method(database)
    result = CliRunner().invoke(main, ["--db", db_path, "report", "method-readiness"])
    assert result.exit_code == 0, result.output
    assert "M-BARE" in result.output
    assert "2 of 2 methods with a gap to close" in result.output


def test_the_footer_counts_the_methods_with_gaps(database: Database) -> None:
    result = CliRunner().invoke(main, ["--db", str(database.path), "report", "method-readiness"])
    assert result.exit_code == 0, result.output
    assert "1 of 1 methods with a gap to close" in result.output


def test_the_report_writes_a_file(database: Database, tmp_path: Path) -> None:
    db_path = _bare_method(database)
    target = tmp_path / "readiness.csv"
    result = CliRunner().invoke(
        main, ["--db", db_path, "report", "method-readiness", "--out", str(target)]
    )
    assert result.exit_code == 0, result.output
    assert "M-BARE" in target.read_text()
