"""Invoice the first release once and require independent verification."""

from datetime import datetime, timezone

import pytest

from lab_setup import CLIENT, METHOD, METHOD_ANALYTE, _received_sample, _released_result
from specima.clock import FixedClock
from specima.errors import RuleViolation
from specima.store.billing import BillingRepository
from specima.store.db import Database
from specima.store.results import ResultRepository
from specima.store.runs import RunRepository
from specima.store.testing import TestRepository as Orders


def test_december_release_due_in_january_is_billed_only_in_december(database: Database) -> None:
    database.clock = FixedClock(datetime(2026, 12, 30, 12, tzinfo=timezone.utc))
    _, test_id, result_id = _released_result(database)
    database.execute(
        "UPDATE sample_tests SET due_at = '2027-01-02T07:00:00Z' WHERE id = ?", (test_id,)
    )
    repo = BillingRepository(database)
    december = {
        "client_id": CLIENT,
        "period_start": "2026-12-01",
        "period_end": "2026-12-31",
        "issue_date": "2026-12-31",
    }
    january = {
        "client_id": CLIENT,
        "period_start": "2027-01-01",
        "period_end": "2027-01-31",
        "issue_date": "2027-01-31",
    }
    assert repo.draft_invoice(**december).lines == ((test_id, 2500),)
    with pytest.raises(RuleViolation, match="nothing released"):
        repo.draft_invoice(**january)
    # A later correction must not move the test into a different billing month.
    database.clock = FixedClock(datetime(2027, 1, 2, tzinfo=timezone.utc))
    results = ResultRepository(database)
    results.amend_result(actor="hala", result_id=result_id, value="7.6", comment="correction")
    # The December run must still carry the fee while the correction is checked.
    assert repo.draft_invoice(**december).lines == ((test_id, 2500),)
    results.verify_result(actor="nour", result_id=result_id)
    results.release_result(actor="nour", result_id=result_id)
    assert repo.draft_invoice(**december).lines == ((test_id, 2500),)
    with pytest.raises(RuleViolation, match="nothing released"):
        repo.draft_invoice(**january)
    assert repo.build_invoice(actor="office", **december).total_cents == 2500
    for period in (december, january):
        with pytest.raises(RuleViolation, match="nothing released"):
            repo.build_invoice(actor="office", **period)
    assert database.scalar("SELECT count(*) FROM invoice_lines") == 1


def test_release_and_due_date_in_same_month_still_bill_once(database: Database) -> None:
    _, test_id, _ = _released_result(database)
    repo = BillingRepository(database)
    march = {
        "client_id": CLIENT,
        "period_start": "2026-03-01",
        "period_end": "2026-03-31",
        "issue_date": "2026-03-31",
    }
    assert repo.draft_invoice(**march).lines == ((test_id, 2500),)
    assert repo.build_invoice(actor="office", **march).total_cents == 2500
    with pytest.raises(RuleViolation, match="nothing released"):
        repo.build_invoice(actor="office", **march)


@pytest.mark.parametrize("actor", ["hala", " HALA "])
def test_result_author_cannot_verify_even_with_different_spelling(
    database: Database, actor: str
) -> None:
    test = Orders(database).order_test(
        actor="nour", sample_id=_received_sample(database), method_analyte_id=METHOD_ANALYTE
    )
    runs = RunRepository(database)
    run = runs.create_run(actor="nour", method_id=METHOD, analyst="hala")
    runs.attach_test(actor="nour", run_id=run.id, test_id=test.id, position=1)
    runs.start_run(actor="nour", run_id=run.id)
    results = ResultRepository(database)
    result = results.enter_result(actor="hala", test_id=test.id, value="7.4")
    with pytest.raises(RuleViolation, match="different"):
        results.verify_result(actor=actor, result_id=result.id)
    assert results.get_result(result.id).status == "draft"
    assert database.scalar("SELECT count(*) FROM audit_entries WHERE action='result.verify'") == 0
    verified = results.verify_result(actor="nour", result_id=result.id)
    assert verified.verified_by == "nour"
    assert verified.status == "verified"


def test_a_correction_is_verified_by_someone_other_than_its_author(database: Database) -> None:
    _, _, result_id = _released_result(database)
    results = ResultRepository(database)
    results.amend_result(actor="nour", result_id=result_id, value="7.6", comment="correction")
    with pytest.raises(RuleViolation, match="different"):
        results.verify_result(actor=" Nour ", result_id=result_id)
    assert results.get_result(result_id).status == "amended"
    assert results.verify_result(actor="hala", result_id=result_id).verified_by == "hala"
