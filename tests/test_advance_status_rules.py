"""The generic status move cannot skip the rules the named moves carry.

`sample verify` refuses while a test on the sample is still open, and `sample release` refuses while
a value is waiting to be verified. Both rules live in the sample's progress functions, and the
generic `advance_status` moved the same two statuses through the state machine alone - so the
machine's transitions were enforced on one path and the laboratory's rules on the other.
"""

from __future__ import annotations

import pytest

from lab_setup import METHOD_ANALYTE, _received_sample, _released_result
from specima.errors import RuleViolation
from specima.store.db import Database
from specima.store.samples import SampleRepository
from specima.store.testing import TestRepository


def test_a_verify_through_the_generic_move_is_refused(database: Database) -> None:
    sample_id = _received_sample(database)
    TestRepository(database).order_test(
        actor="nour", sample_id=sample_id, method_analyte_id=METHOD_ANALYTE
    )
    samples = SampleRepository(database)
    samples.advance_status(actor="nour", sample_id=sample_id, action="start_testing")
    with pytest.raises(RuleViolation) as caught:
        samples.advance_status(actor="nour", sample_id=sample_id, action="verify")
    assert "verify" in str(caught.value)


def test_a_release_through_the_generic_move_is_refused(database: Database) -> None:
    sample_id, _, _ = _released_result(database)
    samples = SampleRepository(database)
    with pytest.raises(RuleViolation) as caught:
        samples.advance_status(actor="nour", sample_id=sample_id, action="release")
    assert "release" in str(caught.value)


def test_the_named_moves_still_work(database: Database) -> None:
    sample_id, _, _ = _released_result(database)
    samples = SampleRepository(database)
    verified = samples.verify_sample(actor="nour", sample_id=sample_id, by="dr hala")
    assert verified.status == "verified"
    released = samples.release_sample(actor="nour", sample_id=sample_id, by="dr hala")
    assert released.status == "released"
