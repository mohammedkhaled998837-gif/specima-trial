"""How long the unbilled money has been waiting, bucketed.

The unbilled report says how much money is sitting on released work and the per-test report says
which tests; neither says whether the pile is a week old or a year. The difference is the whole
conversation: work released a week ago is a billing run that has not happened yet, and work released
a year ago is either a dispute or a rule that has never worked.

Each row is one age band - up to 30 days, 31 to 60, 61 to 90 and beyond - with the number of tests,
what they are worth and their share of everything unbilled. The age is counted from the release, the
day the work could first be charged.
"""

from typing import Any

from specima.store.base import Database
from specima.store.unbilled import unbilled_tests

BANDS = (
    ("0-30 days", 0, 30),
    ("31-60 days", 31, 60),
    ("61-90 days", 61, 90),
    ("over 90 days", 91, None),
)


def unbilled_age(
    database: Database, *, at: str, client_code: str | None = None
) -> list[dict[str, Any]]:
    """Unbilled released work banded by how long it has waited, oldest band last."""
    counted: dict[str, dict[str, Any]] = {
        label: {"band": label, "tests": 0, "value_cents": 0, "oldest_days": 0}
        for label, _, _ in BANDS
    }
    total = 0
    for test in unbilled_tests(database, at=at, client_code=client_code):
        age, value = int(test["days"]), int(test["price_cents"])
        total += value
        entry = counted[_band_for(age)]
        entry["tests"] = int(entry["tests"]) + 1
        entry["value_cents"] = int(entry["value_cents"]) + value
        entry["oldest_days"] = max(int(entry["oldest_days"]), age)
    rows = [entry for entry in counted.values() if int(entry["tests"]) > 0]
    for entry in rows:
        entry["share_bp"] = 0 if total == 0 else int(entry["value_cents"]) * 10_000 // total
    return rows


def _band_for(age: int) -> str:
    """The label of the band an age falls in."""
    for label, low, high in BANDS:
        if age >= low and (high is None or age <= high):
            return label
    return BANDS[-1][0]
