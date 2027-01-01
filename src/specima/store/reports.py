"""Operational reports: how long work takes, how much is waiting, what is late.

These are set-based queries, not loops: one statement per report, aggregated in
SQLite, so a laboratory with a year of history still gets an answer in one pass.

Turnaround is measured from the instant a test was ordered to the instant its
result was released, in whole minutes, because that is what a client contract
promises. Workload counts what is on the bench now. Overdue counts what has
passed its due date and is still not released.
"""

from calendar import monthrange
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from specima.clock import format_instant, parse_date, parse_instant
from specima.errors import InputError
from specima.records import Record, record
from specima.store.base import Database
from specima.store.lookup import client_id_by_code
from specima.store.reports_due import coming_due, overdue

__all__ = [
    "Turnaround",
    "coming_due",
    "day_window",
    "instrument_usage",
    "overdue",
    "releases_by_day",
    "turnaround",
    "turnaround_by_method",
    "window",
    "workload",
]


@record
class Turnaround(Record):
    """Released work in a window, with the minutes it took."""

    released: int
    mean_minutes: int
    worst_minutes: int
    within_target: int
    target_minutes: int

    @property
    def within_target_percent(self) -> float:
        if not self.released:
            return 0.0
        return round(100.0 * self.within_target / self.released, 2)


def turnaround(
    database: Database,
    *,
    since: str,
    until: str,
    target_minutes: int = 2880,
    client_id: str | None = None,
) -> Turnaround:
    """Turnaround for results released inside the window.

    ``client_id`` measures one client's work against the same promise the whole
    laboratory is measured against, so a contract review quotes the same definition
    of turnaround, only over that client's samples.
    """
    if isinstance(target_minutes, bool) or not isinstance(target_minutes, int):
        raise InputError("the target must be whole minutes")
    if target_minutes <= 0:
        raise InputError("the target must be positive", target_minutes=target_minutes)
    start, end = window(since, until)
    row = database.query_one(
        """
        SELECT count(*) AS released,
               coalesce(avg(minutes), 0) AS mean_minutes,
               coalesce(max(minutes), 0) AS worst_minutes,
               coalesce(sum(CASE WHEN minutes <= ? THEN 1 ELSE 0 END), 0) AS within_target
        FROM (
            SELECT CAST(
                       (julianday(r.verified_at) - julianday(st.ordered_at)) * 24 * 60 AS INTEGER
                   ) AS minutes
            FROM results r
            JOIN sample_tests st ON st.id = r.sample_test_id
            WHERE r.status IN ('released', 'amended')
              AND r.verified_at IS NOT NULL
              AND r.verified_at >= ? AND r.verified_at < ?
              AND (? IS NULL OR st.sample_id IN (
                  SELECT id FROM samples WHERE client_id = ?
              ))
        )
        """,
        (target_minutes, start, end, client_id, client_id),
    )
    if row is None:
        return Turnaround(0, 0, 0, 0, target_minutes)
    return Turnaround(
        released=int(str(row["released"])),
        mean_minutes=round(float(str(row["mean_minutes"]))),
        worst_minutes=round(float(str(row["worst_minutes"]))),
        within_target=int(str(row["within_target"])),
        target_minutes=target_minutes,
    )


def workload(database: Database, *, client_id: str | None = None) -> list[dict[str, Any]]:
    """How much work sits in each stage of the bench right now.

    ``client_id`` counts one client's share of the bench, which is the number a
    supervisor quotes when that client asks how their work is going. The bench's own
    figure is the same count over every client.
    """
    rows = database.query_all(
        """
        SELECT st.status AS status, count(*) AS count
        FROM sample_tests st
        JOIN samples s ON s.id = st.sample_id
        WHERE (? IS NULL OR s.client_id = ?)
        GROUP BY st.status
        ORDER BY st.status
        """,
        (client_id, client_id),
    )
    return [{"status": row["status"], "count": int(str(row["count"]))} for row in rows]


def releases_by_day(
    database: Database, *, since: str, until: str, client_id: str | None = None
) -> list[dict[str, Any]]:
    """How many results were released on each day of the window.

    ``client_id`` narrows the days the same way it narrows the turnaround beside
    them, so a client's chart and a client's figure never disagree.
    """
    start, end = window(since, until)
    rows = database.query_all(
        """
        SELECT substr(r.verified_at, 1, 10) AS day, count(*) AS count
        FROM results r
        JOIN sample_tests st ON st.id = r.sample_test_id
        JOIN samples s ON s.id = st.sample_id
        WHERE r.status IN ('released', 'amended')
          AND r.verified_at >= ? AND r.verified_at < ?
          AND (? IS NULL OR s.client_id = ?)
        GROUP BY day
        ORDER BY day
        """,
        (start, end, client_id, client_id),
    )
    return [{"day": row["day"], "count": int(str(row["count"]))} for row in rows]


def instrument_usage(database: Database, *, since: str, until: str) -> list[dict[str, Any]]:
    """How much work each instrument carried in a window.

    The quality manager reads this beside the calibration dates: an instrument
    that carried a third of the laboratory's runs is the one whose calibration
    and maintenance matter most, and an instrument with runs but no calibration
    is a finding rather than a statistic.
    """
    start, end = window(since, until)
    rows = database.query_all(
        """
        SELECT i.code AS instrument, i.name AS name, i.status AS status,
               i.calibration_due_on AS calibration_due_on,
               count(DISTINCT r.id) AS runs,
               coalesce(count(DISTINCT rt.sample_test_id), 0) AS tests,
               coalesce(count(DISTINCT q.id), 0) AS controls
        FROM instruments i
        LEFT JOIN runs r ON r.instrument_id = i.id AND r.created_at >= ? AND r.created_at < ?
        LEFT JOIN run_tests rt ON rt.run_id = r.id
        LEFT JOIN qc_results q ON q.run_id = r.id
        GROUP BY i.id
        ORDER BY runs DESC, i.code
        """,
        (start, end),
    )
    return [
        {
            "instrument": row["instrument"],
            "name": row["name"],
            "status": row["status"],
            "calibration_due_on": row["calibration_due_on"],
            "runs": int(row["runs"]),
            "tests": int(row["tests"]),
            "controls": int(row["controls"]),
        }
        for row in rows
    ]


def turnaround_by_method(
    database: Database,
    *,
    since: str,
    until: str,
    target_minutes: int = 2880,
    client_id: str | None = None,
) -> list[dict[str, Any]]:
    """Turnaround for each method-analyte released inside the window.

    A laboratory's turnaround promise is per method, not per client: the bench
    asks which test is the one that misses its window. The grouping is by the
    method-analyte the work was ordered against, and the percentage is computed
    here from the same counts the row prints, so the number and the table agree.
    ``client_id`` narrows the same table to one client's methods, which is the
    version that goes into their review.
    """
    if isinstance(target_minutes, bool) or not isinstance(target_minutes, int):
        raise InputError("the target must be whole minutes")
    if target_minutes <= 0:
        raise InputError("the target must be positive", target_minutes=target_minutes)
    start, end = window(since, until)
    rows = database.query_all(
        """
        SELECT m.code AS method, a.code AS analyte,
               count(*) AS released,
               CAST(avg(minutes) AS INTEGER) AS mean_minutes,
               max(minutes) AS worst_minutes,
               sum(CASE WHEN minutes <= ? THEN 1 ELSE 0 END) AS within_target
        FROM (
            SELECT CAST(
                       (julianday(r.verified_at) - julianday(st.ordered_at)) * 24 * 60 AS INTEGER
                   ) AS minutes,
                   st.method_analyte_id AS method_analyte_id
            FROM results r
            JOIN sample_tests st ON st.id = r.sample_test_id
            WHERE r.status IN ('released', 'amended')
              AND r.verified_at IS NOT NULL
              AND r.verified_at >= ? AND r.verified_at < ?
              AND (? IS NULL OR st.sample_id IN (
                  SELECT id FROM samples WHERE client_id = ?
              ))
        ) timed
        JOIN method_analytes ma ON ma.id = timed.method_analyte_id
        JOIN methods m ON m.id = ma.method_id
        JOIN analytes a ON a.id = ma.analyte_id
        GROUP BY m.code, a.code
        ORDER BY released DESC, m.code, a.code
        """,
        (target_minutes, start, end, client_id, client_id),
    )
    report: list[dict[str, Any]] = []
    for row in rows:
        released = int(row["released"])
        within = int(row["within_target"])
        report.append(
            {
                "method": str(row["method"]),
                "analyte": str(row["analyte"]),
                "released": released,
                "mean_minutes": int(row["mean_minutes"]),
                "worst_minutes": int(row["worst_minutes"]),
                "within_target": within,
                "met_target_percent": round(100.0 * within / released, 2) if released else 0.0,
            }
        )
    return report


def sum_by_month(database: Database, sql: str, parameters: tuple[object, ...]) -> dict[str, int]:
    """Run a query that groups by month and return it as a month-to-amount map.

    The throughput and cash-flow reports each count three things by month; the grouping is
    the same and only the table differs, so the map is built here once. The query selects
    its figure as ``amount`` and its month as ``month``, and nothing else.
    """
    return {
        str(row["month"]): int(str(row["amount"])) for row in database.query_all(sql, parameters)
    }


def window(since: str, until: str) -> tuple[str, str]:
    """The half-open window the reports use, as normalised instants."""
    start = format_instant(parse_instant(since))
    end = format_instant(parse_instant(until))
    if end <= start:
        raise InputError("the window must end after it starts", **{"from": since, "to": until})
    return start, end


def posting_window(since: str, until: str) -> tuple[str, str]:
    """Convert a half-open instant interval to inclusive midnight posting days."""
    if len(since) == len(until) == 10:
        return day_window(since, until)
    start, end = window(since, until)
    return (
        start[:10] if start[11:] == "00:00:00Z" else day_after(start[:10]),
        day_before(end[:10]) if end[11:] == "00:00:00Z" else end[:10],
    )


QUARTER_MONTHS = 3


def quarter_of(month: str) -> str:
    """The quarter a ``YYYY-MM`` month belongs to, as ``YYYY-Qn``.

    A quarterly return is three months added together, so the month reports stay the only
    place a figure is calculated and a quarter is a grouping of them rather than a second
    query that could disagree with the months it is made of.
    """
    return f"{month[:4]}-Q{(int(month[5:7]) - 1) // QUARTER_MONTHS + 1}"


def fold_months(
    rows: Sequence[Mapping[str, Any]], *, fields: Sequence[str]
) -> list[dict[str, Any]]:
    """Add a month-by-month report up into quarters, in the order the months came.

    The revenue and tax reports are built per month because that is how a document is
    dated; a quarter is a filing period, so it is the same figures added and the addition
    is written once here instead of in each report that needs a quarter.
    """
    quarters: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = quarter_of(str(row["month"]))
        entry = quarters.setdefault(key, {"quarter": key, **dict.fromkeys(fields, 0)})
        for field in fields:
            entry[field] += int(row[field])
    return [quarters[key] for key in sorted(quarters)]


def day_after(day: str) -> str:
    """The day after a day, so a window can be read half open on a timestamp column.

    Several reads end a window on a timestamp rather than a date, and each of them carried the same
    two lines to turn an inclusive last day into an exclusive bound. One copy lives here.
    """
    return (parse_date(day) + timedelta(days=1)).isoformat()


def day_before(day: str) -> str:
    """The day before a day, so a window can be read closed on a date column."""
    return (parse_date(day) - timedelta(days=1)).isoformat()


def day_window(since: str, until: str) -> tuple[str, str]:
    """The two ends of a window of days, refusing one that ends before it starts.

    Four reports read a window of days and each carried the same three lines: parse
    both ends, refuse a reversed window, hand back the normalised days. The rule is one
    rule - a month that ends before it starts is a typo, not a report - so it is
    written once and the reports ask for it.
    """
    start = parse_date(since).isoformat()
    end = parse_date(until).isoformat()
    if end < start:
        raise InputError(
            "the window must end on or after the day it starts", **{"from": since, "to": until}
        )
    return start, end


ISSUED_IN_WINDOW = """FROM bill_postings i
    JOIN clients c ON c.id = i.client_id
    WHERE substr(i.issue_date, 1, 10) BETWEEN ? AND ?
      AND (? IS NULL OR c.id = ?)"""


WRITTEN_OFF_IN_WINDOW = """FROM audit_entries a
    JOIN invoices i ON i.id = a.entity_id
    JOIN clients c ON c.id = i.client_id
    JOIN credit_notes cn ON cn.id = (SELECT cn2.id FROM credit_notes cn2
                                     WHERE cn2.invoice_id = i.id
                                     ORDER BY cn2.write_off DESC,cn2.issued_on DESC,
                                              cn2.amount_cents DESC LIMIT 1)"""


def month_windows(since: str, until: str) -> list[tuple[str, str]]:
    """The whole months a window covers, as first-day and last-day pairs, oldest first.

    A pace report compares one month with the same month a year earlier, so it needs the months
    themselves rather than the days: a window that opens mid-month belongs to that month, and one
    that closes mid-month belongs to its own.
    """
    first = parse_date(since[:10]).replace(day=1)
    last = parse_date(until[:10])
    windows: list[tuple[str, str]] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])
        windows.append((start.isoformat(), end.isoformat()))
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return windows


def month_ends_back(day: date, months: int) -> list[date]:
    """The last ``months`` month-ends up to the month of ``day``, oldest first.

    A trend report reads the same figure at the end of each month, and two of them needed the same
    arithmetic: walk back a month at a time and take the last day of each. A month with thirty-one
    days and one with twenty-eight are both month-ends here, which is the point.
    """
    ends: list[date] = []
    year, month = day.year, day.month
    for _ in range(months):
        ends.append(date(year, month, monthrange(year, month)[1]))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(ends))


def prior_year_window(since: str, until: str) -> tuple[str, str]:
    """The same months a year earlier, as whole months.

    A month-on-month comparison of a seasonal business reads noise, so the reports that ask whether
    something is growing read the same month a year before. Two of them needed the arithmetic, so it
    lives here: the first day of the month a year before the window opens, and the last day of the
    month a year before it closes.
    """
    start = parse_date(since[:10])
    end = parse_date(until[:10])
    earlier_start = date(start.year - 1, start.month, 1)
    earlier_year = end.year - 1
    earlier_end = date(earlier_year, end.month, monthrange(earlier_year, end.month)[1])
    return earlier_start.isoformat(), earlier_end.isoformat()


def window_scope(
    database: Database, *, since: str, until: str, client_code: str | None
) -> tuple[str, str, str | None]:
    """The window a report reads and the account it is narrowed to, read one way.

    Every window report starts the same way: two days normalised to their date part, a reversed
    window refused, and a client code turned into the identifier the queries bind. Written out in
    each module it was four lines copied twelve times, which is how the same window ended up
    interpreted two ways - and why half the reports answered a reversed window with an empty table
    while the other half refused it.
    """
    start, end = day_window(since[:10], until[:10])
    client_id = None if client_code is None else client_id_by_code(database, client_code)
    return start, end, client_id


def scope_and_rows(
    database: Database, *, since: str, until: str, client_code: str | None = None
) -> tuple[tuple[str, str, str | None], list[dict[str, Any]]]:
    """The resolved window and account, with the empty row list the report fills.

    Nine window reports opened with the same six lines: the scope resolved and the list
    they append to. The opening is one shape, so it is written once and a report starts
    with its scope and its list together.
    """
    return window_scope(database, since=since, until=until, client_code=client_code), []


def window_rows(
    database: Database, *, since: str, until: str, client_code: str | None, sql: str
) -> list[Any]:
    """Run one window query with the window and the account already bound.

    A window report reads its rows the same way every time: the window normalised, the client code
    turned into an identifier, and both bound in that order. Six reports wrote those four lines out
    themselves, which is the block the duplication gate counts.
    """
    start, end, client_id = window_scope(
        database, since=since, until=until, client_code=client_code
    )
    return database.query_all(sql, (start, end, client_id, client_id))


def days_since(due: str, day: date) -> int:
    """Whole days between a due date and a report day, zero when there is no due date."""
    if not due:
        return 0
    return max((day - parse_date(due[:10])).days, 0)
