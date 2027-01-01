"""How long the unbilled money has been waiting, bucketed.

The unbilled report says how much money is sitting on released work and the per-test report says
which tests; neither says whether the pile is a week old or a year. The difference is the whole
conversation: work a week past its due date is a billing run that has not happened yet, and work a
year past it is either a dispute or a rule that has never worked.

Each row is one age band - up to 30 days, 31 to 60, 61 to 90 and beyond - with the number of tests,
what they are worth and their share of everything unbilled. The age is counted from the test's due
date, the day the work was promised, and only work due on or before the report day is counted.
"""

from typing import Any

from specima.clock import parse_date
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.money_days import as_of

AGE_SQL = """
    SELECT t.id AS test,
           t.due_at AS due_at,
           t.price_cents AS price_cents
    FROM sample_tests t
    JOIN samples s ON s.id = t.sample_id
    WHERE t.status = 'released'
      AND NOT EXISTS (SELECT 1 FROM billed_work il JOIN invoices i ON i.id=il.invoice_id
                      WHERE il.sample_test_id=t.id AND i.status<>'void')
      AND coalesce((SELECT min(substr(a.at,1,10)) FROM results r
                    JOIN audit_entries a ON a.entity_id=r.id AND a.action='result.release'
                    WHERE r.sample_test_id=t.id),'')<=(SELECT day FROM cutoff)
      AND substr(t.due_at, 1, 10) <= ?
      AND (? IS NULL OR s.client_id = ?)
"""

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
    day = parse_date(at[:10])
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    counted: dict[str, dict[str, Any]] = {
        label: {"band": label, "tests": 0, "value_cents": 0, "oldest_days": 0}
        for label, _, _ in BANDS
    }
    total = 0
    for row in as_of(database, at, AGE_SQL, (day.isoformat(), client_id, client_id)):
        due = str(row["due_at"] or "")[:10]
        age = 0 if not due else max((day - parse_date(due)).days, 0)
        value = int(str(row["price_cents"] or 0))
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
