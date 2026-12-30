"""What the bench owes today: the work still inside its hold window, and the work
that has left it.

The two questions are one subject and two directions. `coming_due` is the bench
planning its day - what has to be run before its window closes, soonest first.
`overdue` is after the fact - the window has closed and the work is not released.
They read the same columns of `sample_tests` and are answered in one pass each, so
they live together and apart from the reports that measure how long work took.

`store/reports.py` re-exports both, so a caller keeps importing them from the
report aggregate.
"""

from __future__ import annotations

from typing import Any

from specima.clock import add_hours, format_instant, parse_instant
from specima.errors import InputError
from specima.store.base import Database
from specima.store.sample_records import MATRICES


def _require_matrix(matrix: str | None) -> str | None:
    """The matrix the bench lists by, or a refusal naming the ones that exist."""
    if matrix is not None and matrix not in MATRICES:
        raise InputError("unknown matrix", matrix=matrix, known=list(MATRICES))
    return matrix


def coming_due(
    database: Database,
    *,
    at: str,
    within_hours: int,
    client_id: str | None = None,
    matrix: str | None = None,
) -> list[dict[str, Any]]:
    """Tests whose hold window closes between now and ``within_hours`` from now.

    `overdue` is after the fact: the window has already closed. This is the bench
    planning its day - what has to be run before it closes - so it counts the work
    that is still open and orders it by the instant it runs out, soonest first. One
    client's share of that day is the same question asked by the clerk taking their
    call, which is what ``client_id`` narrows it to; ``matrix`` narrows it to the
    samples whose holding time and method set are the same, which is what the
    planner schedules together.
    """
    matrix = _require_matrix(matrix)
    if isinstance(within_hours, bool) or not isinstance(within_hours, int):
        raise InputError("the horizon must be whole hours")
    if within_hours <= 0:
        raise InputError("the horizon must be positive", within_hours=within_hours)
    moment = parse_instant(at)
    horizon = format_instant(add_hours(moment, within_hours))
    rows = database.query_all(
        """
        SELECT st.id AS id, s.code AS sample, s.matrix AS matrix, st.status AS status,
               st.due_at AS due_at, st.rush AS rush
        FROM sample_tests st
        JOIN samples s ON s.id = st.sample_id
        WHERE st.status NOT IN ('released', 'cancelled')
          AND st.due_at >= ? AND st.due_at <= ?
          AND (? IS NULL OR s.client_id = ?)
          AND (? IS NULL OR s.matrix = ?)
        ORDER BY st.due_at, s.code
        """,
        (format_instant(moment), horizon, client_id, client_id, matrix, matrix),
    )
    return [
        {
            "sample": row["sample"],
            "matrix": row["matrix"],
            "status": row["status"],
            "due_at": row["due_at"],
            "hours_left": round(
                (parse_instant(str(row["due_at"])) - moment).total_seconds() / 3600, 1
            ),
            "rush": bool(row["rush"]),
        }
        for row in rows
    ]


def overdue(
    database: Database, *, at: str, client_id: str | None = None, matrix: str | None = None
) -> list[dict[str, Any]]:
    """Tests past their due date that are not released or cancelled.

    ``client_id`` narrows it the way ``coming_due`` does: the same question asked by the
    clerk taking one client's call, not a different report. ``matrix`` is the same
    narrowing one level down: the samples the same bench station handles.
    """
    matrix = _require_matrix(matrix)
    moment = format_instant(parse_instant(at))
    rows = database.query_all(
        """
        SELECT st.id AS id, s.code AS sample, st.status AS status, st.due_at AS due_at
        FROM sample_tests st
        JOIN samples s ON s.id = st.sample_id
        WHERE st.status NOT IN ('released', 'cancelled')
          AND st.due_at < ?
          AND (? IS NULL OR s.client_id = ?)
          AND (? IS NULL OR s.matrix = ?)
        ORDER BY st.due_at
        """,
        (moment, client_id, client_id, matrix, matrix),
    )
    return [
        {
            "id": row["id"],
            "sample": row["sample"],
            "status": row["status"],
            "due_at": row["due_at"],
        }
        for row in rows
    ]
