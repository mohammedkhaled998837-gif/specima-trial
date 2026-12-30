"""The throughput reports: how much work came in and went out, month by month.

Its own module for the same reason the other report commands have theirs: a command
module is read in one go, and this question - capacity - is not the question the
turnaround or the money reports answer.

`amendments` sits here because it reads the same month of entry from the other side: `volume`
counts the releases, and `amendments` counts how many of them had to be corrected afterwards.
"""

from typing import Any

from specima.cli.support import ReportSpec, summed_footer, window_report, without_client
from specima.store.amendments import amendment_methods, result_amendments
from specima.store.clients import ClientRepository
from specima.store.db import Database
from specima.store.sample_value import sample_value
from specima.store.volume import volume

VOLUME_COLUMNS = ("month", "samples", "tests", "released")
AMENDMENT_COLUMNS = ("month", "results", "amended", "amendment_bp")


def _load(database: Database, **options: Any) -> list[dict[str, Any]]:
    """Count a window's work, narrowing to one client when a code is given."""
    code = options.get("client_code")
    client_id = None if code is None else ClientRepository(database).by_code_or_fail(str(code)).id
    since = str(options["since"])
    until = str(options["until"])
    return volume(database, since=since, until=until, client_id=client_id)


def _total(rows: Any) -> str:
    samples = sum(row["samples"] for row in rows)
    return f"\n{samples} samples, {sum(row['tests'] for row in rows)} tests"


report_volume = window_report(
    ReportSpec(
        "volume",
        _load,
        VOLUME_COLUMNS,
        "nothing in this window",
        "Samples, tests and releases per month.",
        "Write the table here as a delimited file.",
        footer=_total,
        client_help="Only this client's work.",
    )
)


report_amendments = window_report(
    ReportSpec(
        "amendments",
        without_client(result_amendments),
        AMENDMENT_COLUMNS,
        "no results were entered in this window",
        "Results entered month by month, and how many were amended after release.",
        "Write the months here as a delimited file.",
        footer=summed_footer("amended", "results amended", "months"),
    ),
    with_client=False,
)


METHOD_COLUMNS = ("method", "name", "results", "amended", "amendment_bp")

report_amendment_methods = window_report(
    ReportSpec(
        "amendment-methods",
        without_client(amendment_methods),
        METHOD_COLUMNS,
        "no results were entered in this window",
        "Which methods had their results amended, worst first.",
        "Write the methods here as a delimited file.",
        footer=summed_footer("amended", "results amended", "methods"),
    ),
    with_client=False,
)


VALUE_COLUMNS = (
    "client",
    "name",
    "month",
    "samples",
    "tests",
    "value_cents",
    "value_per_sample_cents",
)

report_sample_value = window_report(
    ReportSpec(
        "sample-value",
        sample_value,
        VALUE_COLUMNS,
        "no sample was collected in this window",
        "What an average sample is worth to each account, month by month.",
        "Write the months here as a delimited file.",
        client_help="Only this client's samples.",
    )
)
