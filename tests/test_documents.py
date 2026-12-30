"""The guard files must keep the sections that make them useful.

A document is a guard when someone relies on it to recover: the runbook when a run
fails, the command reference when a flag is forgotten, the README when the project
is handed over. A guard file that loses a section fails silently - it still exists,
it still opens, and the part that mattered is gone - so each one is checked here by
the headings it must keep, and `docs/guard-files.md` names the test that guards it.

Deleting a test file or replacing one is not a way to change behaviour: this file
is one of the tests that would notice.
"""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# file -> the headings or lines it must contain to still be the document it was
GUARDS: dict[str, tuple[str, ...]] = {
    "README.md": (
        "## Install",
        "## Quick start",
        "## Exit codes",
        "## Error tracking",
        "## Monitoring",
        "## Configuration",
        "## Troubleshooting",
        "## Where things live",
    ),
    "docs/command-reference.md": (
        "## `specima doctor`",
        "## `specima db`",
        "## `specima report statement`",
        "## `specima report receivables`",
        "## `specima metrics`",
        "### `sample dispose CODE`",
        "| `result pending [--stage STAGE]` |",
        "| `instrument due --on DAY [--within N]` |",
    ),
    "docs/runbook.md": ("## ",),
    "docs/architecture.md": (
        "**One home per rule.**",
        "**One home for what an invoice owes.**",
        "## Deliberate limits",
    ),
    "docs/releases.md": (
        "## How a tag is created",
        "## What is measured",
        "## Measurement log",
    ),
    "docs/security.md": ("## ",),
    "CONTRIBUTING.md": ("## ", "## The checks a change has to pass"),
    "CHANGELOG.md": ("## [Unreleased]", "## [0.1.0]"),
}


@pytest.mark.parametrize(("name", "required"), sorted(GUARDS.items()))
def test_a_guard_file_keeps_its_sections(name: str, required: tuple[str, ...]) -> None:
    path = ROOT / name
    assert path.exists(), f"{name} is a guard file and is missing"
    text = path.read_text(encoding="utf-8")
    missing = [heading for heading in required if heading not in text]
    assert missing == [], f"{name} lost: {missing}"


def test_every_guard_file_is_named_in_the_tracking_file() -> None:
    """A guard nobody wrote down is a guard nobody notices losing."""
    tracking = (ROOT / "docs" / "guard-files.md").read_text(encoding="utf-8")
    unlisted = [name for name in GUARDS if name not in tracking]
    assert unlisted == [], f"guard files missing from docs/guard-files.md: {unlisted}"


def test_the_tracking_file_names_this_test() -> None:
    tracking = (ROOT / "docs" / "guard-files.md").read_text(encoding="utf-8")
    assert "tests/test_documents.py" in tracking


def test_every_test_file_is_kept() -> None:
    """The suite is additive: a case may be rewritten, a file may not disappear.

    The list is the set of test files that existed at 0.9.0; a new one is welcome,
    a missing one is a regression unless it is removed in the same change that
    moves its cases somewhere else, which the changelog records.
    """
    tests = {path.name for path in (ROOT / "tests").glob("test_*.py")}
    expected = {
        "test_aliquots.py",
        "test_billing.py",
        "test_billing_interactions.py",
        "test_cli.py",
        "test_cli_billing.py",
        "test_cli_catalog.py",
        "test_cli_compliance.py",
        "test_cli_flow.py",
        "test_cli_reports.py",
        "test_cli_surface.py",
        "test_cli_transactions.py",
        "test_clock.py",
        "test_compliance.py",
        "test_docs.py",
        "test_documents.py",
        "test_errors.py",
        "test_hold_extensions.py",
        "test_ids.py",
        "test_instruments.py",
        "test_intake.py",
        "test_logging.py",
        "test_metrics.py",
        "test_money.py",
        "test_ops.py",
        "test_pricing.py",
        "test_qc.py",
        "test_quantity.py",
        "test_release_script.py",
        "test_render_and_audit.py",
        "test_report_qc.py",
        "test_reports.py",
        "test_results_import.py",
        "test_sqlident.py",
        "test_state.py",
        "test_store_db.py",
        "test_store_migrations.py",
        "test_telemetry.py",
        "test_testing.py",
        "test_validation.py",
        "test_version.py",
    }
    missing = sorted(expected - tests)
    assert missing == [], f"test files disappeared: {missing}"
