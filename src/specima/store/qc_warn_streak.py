"""How many runs in a row a method's controls have warned.

A single warning is noise: one point outside two standard deviations happens, and the run is still
fit to report. A run of warnings is a method drifting, and it shows up in the verdict counts as a
share that looks ordinary - three warnings out of thirty is a tenth of the work either way, whether
they were spread over a quarter or fell in one week. The streak is what the bench watches.

Each row is a method with the controls recorded in the window, how many of them warned and failed,
and the longest run of consecutive non-pass verdicts in the order the runs were created. A method
whose longest streak is one is behaving; one that reached four is the next failure. The longest
streak comes first.
"""

from typing import Any

from specima.store.base import Database
from specima.store.reports import day_window

VERDICT_SQL = """
    SELECT m.code AS method,
           m.name AS name,
           r.created_at AS run_at,
           q.verdict AS verdict
    FROM qc_results q
    JOIN runs r ON r.id = q.run_id
    JOIN methods m ON m.id = r.method_id
    WHERE substr(r.created_at, 1, 10) BETWEEN ? AND ?
    ORDER BY m.code, r.created_at, q.id
"""


def qc_warn_streak(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """Per method: the controls recorded, the warnings and failures, and the longest streak."""
    start, end = day_window(since, until)
    counts: dict[str, dict[str, Any]] = {}
    streaks: dict[str, tuple[int, int]] = {}
    for row in database.query_all(VERDICT_SQL, (start, end)):
        method = str(row["method"])
        entry = counts.setdefault(
            method,
            {
                "method": method,
                "name": str(row["name"]),
                "controls": 0,
                "warns": 0,
                "fails": 0,
            },
        )
        entry["controls"] = int(entry["controls"]) + 1
        verdict = str(row["verdict"])
        if verdict == "warn":
            entry["warns"] = int(entry["warns"]) + 1
        elif verdict == "fail":
            entry["fails"] = int(entry["fails"]) + 1
        current, longest = streaks.get(method, (0, 0))
        current = current + 1 if verdict != "pass" else 0
        streaks[method] = (current, max(longest, current))
    rows: list[dict[str, Any]] = []
    for method, entry in counts.items():
        rows.append({**entry, "longest_streak": streaks[method][1]})
    return sorted(
        rows,
        key=lambda item: (-int(item["longest_streak"]), -int(item["fails"]), str(item["method"])),
    )
