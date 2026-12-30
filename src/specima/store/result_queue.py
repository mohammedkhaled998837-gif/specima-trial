"""The result queue: what is not released yet, and what is holding it up.

The bench asks this every morning, and the answer is a read model over results,
sample tests and runs - no rules of its own. A result that was amended and not
re-verified is on the queue too: a withdrawn value is work to do, not a finished
one.
"""

from typing import Any

from specima.errors import InputError
from specima.store.base import Database


def pending_results(database: Database, *, stage: str | None = None) -> list[dict[str, Any]]:
    """Results that are not released yet, with what is holding each one up.



    The bench asks this every morning: what still has to be verified, and what is

    waiting for its run to complete. A result that has been amended and not yet

    re-verified is on the list too - it is a value the laboratory has withdrawn and

    must deal with, not a finished one.

    """

    if stage is not None and stage not in {"draft", "verified", "amended"}:
        raise InputError(
            "unknown result stage", stage=stage, known=["draft", "verified", "amended"]
        )

    rows = database.query_all(
        """

        SELECT r.id AS id, r.status AS status, r.value AS value, r.qualifier AS qualifier,

               r.entered_at AS entered_at, r.entered_by AS entered_by,

               s.code AS sample, a.code AS analyte,

               (SELECT run.status FROM run_tests rt

                  JOIN runs run ON run.id = rt.run_id

                 WHERE rt.sample_test_id = r.sample_test_id) AS run_status

        FROM results r

        JOIN sample_tests st ON st.id = r.sample_test_id

        JOIN samples s ON s.id = st.sample_id

        JOIN method_analytes ma ON ma.id = st.method_analyte_id

        JOIN analytes a ON a.id = ma.analyte_id

        WHERE r.status <> 'released'

          AND (? IS NULL OR r.status = ?)

        ORDER BY r.entered_at, s.code, a.code

        """,
        (stage, stage),
    )

    return [
        {
            "sample": row["sample"],
            "analyte": row["analyte"],
            "value": str(row["value"]),
            "qualifier": row["qualifier"],
            "status": row["status"],
            "entered_by": row["entered_by"],
            "entered_at": row["entered_at"],
            "run": row["run_status"] or "not in a run",
            "blocked_by": "the run is not complete"
            if row["run_status"] not in {"completed"}
            else "awaiting the next step",
        }
        for row in rows
    ]
