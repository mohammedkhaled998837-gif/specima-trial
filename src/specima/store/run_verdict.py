"""What the controls beside a run say about it.

Kept apart from the rest of the run lifecycle because it is the one question the
lifecycle asks rather than moves: the stored verdicts answer the rules that look
back over the material's history, and the run's own controls are judged together
for the rule that compares two controls in one run. `store/runcontrol.py`
re-exports `run_verdict`, so a caller keeps asking the aggregate.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from specima.domain.qc import ControlPoint, Verdict, evaluate_run

if TYPE_CHECKING:
    from specima.store.runcontrol import Bench


def run_verdict(repository: Bench, run_id: str) -> Verdict:
    """Judge the run from the controls recorded beside it.

    Two things are asked. The verdicts stored as each control was recorded answer
    the rules that look back over the material's history (2-2s, 4-1s, 10x). The
    run's own controls are then judged together, which is the only way the R-4s
    rule can fire: it compares two controls in the same run, across levels, so no
    single control's history can see it.
    """
    rows = repository.database.query_all(
        "SELECT verdict FROM qc_results WHERE run_id = ?", (run_id,)
    )
    if any(row["verdict"] == Verdict.FAIL.value for row in rows):
        return Verdict.FAIL
    points = control_points(repository, run_id)
    judged = evaluate_run(points) if points else None
    if judged is not None and judged.blocks_release:
        return Verdict.FAIL
    if any(row["verdict"] == Verdict.WARN.value for row in rows):
        return Verdict.WARN
    if judged is not None and judged.verdict is Verdict.WARN:
        return Verdict.WARN
    return Verdict.PASS


def control_points(repository: Bench, run_id: str) -> list[ControlPoint]:
    """The run's control results, with the mean and SD that judge each one."""
    return [
        ControlPoint(Decimal(row["value"]), Decimal(row["mean_value"]), Decimal(row["sd_value"]))
        for row in repository.database.query_all(
            """
            SELECT q.value AS value, c.mean_value AS mean_value, c.sd_value AS sd_value
            FROM qc_results q
            JOIN control_limits c ON c.id = (
                SELECT x.id FROM control_limits x
                WHERE x.qc_material_id = q.qc_material_id
                  AND x.method_analyte_id = q.method_analyte_id
                ORDER BY x.effective_from DESC, x.created_at DESC
                LIMIT 1
            )
            WHERE q.run_id = ?
            ORDER BY q.entered_at, q.id
            """,
            (run_id,),
        )
    ]
