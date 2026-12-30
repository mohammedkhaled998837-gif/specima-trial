"""The intake reports: how much arrives, how late, and why work stops.

Read by the person who answers a client's call about a rejected sample, and by whoever decides
whether the courier or the site is the problem.

`rejections` covers the sample at the door. `cancel-reasons` covers the ordered test that was
called off after the sample was accepted, which is a different loss: the sample is here and the
work will not happen, so the reason is worth reading beside the rejections rather than alone.
"""

from specima.cli.support import (
    ReportSpec,
    summed_footer,
    window_report,
    without_client,
)
from specima.store.aliquot_usage import aliquot_usage
from specima.store.container_mix import container_mix
from specima.store.reasons import cancel_reasons, requeue_reasons
from specima.store.receipt_lag import receipt_lag
from specima.store.rejection_pace import rejection_pace
from specima.store.rejection_value import rejection_value
from specima.store.rejections import intake_quality, rejection_reasons
from specima.store.rework import rework_by_method
from specima.store.site_intake import site_intake

INTAKE_COLUMNS = (
    "month",
    "received",
    "rejected",
    "rejection_bp",
    "top_reason",
    "top_reason_count",
)

report_rejections = window_report(
    ReportSpec(
        "rejections",
        intake_quality,
        INTAKE_COLUMNS,
        "nothing was received in this window",
        "What arrived each month, what was turned away, and the reason that accounts for most.",
        "Write the months here as a delimited file.",
        footer=summed_footer("rejected", "samples rejected", "months"),
        client_help="Only this client's samples.",
    )
)


CANCEL_COLUMNS = ("month", "reason", "tests", "cancelled_cents", "share_bp")

report_cancel_reasons = window_report(
    ReportSpec(
        "cancel-reasons",
        without_client(cancel_reasons),
        CANCEL_COLUMNS,
        "nothing was cancelled in this window",
        "Why ordered tests were called off, month by month.",
        "Write the reasons here as a delimited file.",
        footer=summed_footer("tests", "tests cancelled", "reasons"),
    ),
    with_client=False,
)


REQUEUE_COLUMNS = ("month", "reason", "tests", "requeued_cents", "share_bp")

report_requeue_reasons = window_report(
    ReportSpec(
        "requeue-reasons",
        without_client(requeue_reasons),
        REQUEUE_COLUMNS,
        "nothing was requeued in this window",
        "Why tests went back on the worklist, month by month.",
        "Write the reasons here as a delimited file.",
        footer=summed_footer("tests", "tests requeued", "reasons"),
    ),
    with_client=False,
)


ALIQUOT_COLUMNS = ("month", "samples", "aliquots", "used", "unused", "unused_bp")

report_aliquot_usage = window_report(
    ReportSpec(
        "aliquot-usage",
        without_client(aliquot_usage),
        ALIQUOT_COLUMNS,
        "nothing was split in this window",
        "Aliquots taken from each month's intake, and how many were used.",
        "Write the months here as a delimited file.",
        footer=summed_footer("unused", "aliquots unused", "months"),
    ),
    with_client=False,
)


LAG_COLUMNS = ("month", "client", "name", "samples", "mean_days", "worst_days", "late")

report_receipt_lag = window_report(
    ReportSpec(
        "receipt-lag",
        without_client(receipt_lag),
        LAG_COLUMNS,
        "nothing was received in this window",
        "Days from collection to receipt, per client, month by month.",
        "Write the months here as a delimited file.",
        footer=summed_footer("late", "samples past the horizon", "client-months"),
    ),
    with_client=False,
)


SITE_COLUMNS = (
    "month",
    "site",
    "name",
    "client",
    "samples",
    "rejected",
    "rejection_bp",
    "mean_days",
)

report_site_intake = window_report(
    ReportSpec(
        "site-intake",
        without_client(site_intake),
        SITE_COLUMNS,
        "nothing was received in this window",
        "How each monitoring site's samples arrived, month by month.",
        "Write the sites here as a delimited file.",
        footer=summed_footer("rejected", "samples rejected", "site-months"),
    ),
    with_client=False,
)


REJECTION_REASON_COLUMNS = ("month", "reason", "rejected", "share_bp")

report_rejection_reasons = window_report(
    ReportSpec(
        "rejection-reasons",
        rejection_reasons,
        REJECTION_REASON_COLUMNS,
        "nothing was rejected in this window",
        "Every reason a sample was turned away, month by month.",
        "Write the reasons here as a delimited file.",
        footer=summed_footer("rejected", "samples rejected", "reasons"),
        client_help="Only this client's samples.",
    )
)


REWORK_COLUMNS = ("method", "name", "tests", "reworked", "requeues", "rework_bp")

report_rework_methods = window_report(
    ReportSpec(
        "rework-methods",
        without_client(rework_by_method),
        REWORK_COLUMNS,
        "nothing was ordered in this window",
        "Which method's tests went back on the worklist, worst first.",
        "Write the methods here as a delimited file.",
        footer=summed_footer("reworked", "tests requeued", "methods"),
    ),
    with_client=False,
)


CONTAINER_COLUMNS = ("month", "kind", "containers", "samples", "bare", "share_bp")

report_container_mix = window_report(
    ReportSpec(
        "container-mix",
        without_client(container_mix),
        CONTAINER_COLUMNS,
        "nothing was received in this window",
        "What the samples arrived in, month by month.",
        "Write the months here as a delimited file.",
        footer=summed_footer("containers", "containers received", "kinds"),
    ),
    with_client=False,
)


VALUE_COLUMNS = (
    "client",
    "name",
    "month",
    "samples",
    "rejected_samples",
    "lost_cents",
    "ordered_cents",
    "lost_bp",
)

report_rejection_value = window_report(
    ReportSpec(
        "rejection-value",
        rejection_value,
        VALUE_COLUMNS,
        "no sample was collected in this window",
        "What the samples that were turned away were worth, per account and month.",
        "Write the months here as a delimited file.",
        client_help="Only this client's samples.",
    )
)


PACE_COLUMNS = (
    "month",
    "prior_month",
    "rejected_samples",
    "lost_cents",
    "prior_samples",
    "prior_cents",
    "change_cents",
    "change_bp",
)

report_rejection_pace = window_report(
    ReportSpec(
        "rejection-pace",
        rejection_pace,
        PACE_COLUMNS,
        "nothing was rejected in this window",
        "What the rejections cost each month against the same month a year earlier.",
        "Write the months here as a delimited file.",
        footer=summed_footer("lost_cents", "cents lost", "months"),
        client_help="Only this client's samples.",
    )
)
