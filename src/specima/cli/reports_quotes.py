"""The quote reports: what was quoted, what came back accepted, and how long the answer took.

Kept apart from the invoice reports because it answers a question about work that has not
happened yet, and because the person reading it is deciding what to quote next.

`quote-funnel` counts the answers; `quote-response` times them, which is the difference between a
client who says no and a client who answers after the work has gone elsewhere.
"""

from specima.cli.support import ReportSpec, summed_footer, window_report, without_client
from specima.store.quote_concession import quote_concession
from specima.store.quote_funnel import quote_conversion, quote_funnel
from specima.store.quote_invoice_lag import quote_invoice_lag
from specima.store.quote_price_gap import quote_price_gap
from specima.store.quote_response import quote_response

FUNNEL_COLUMNS = (
    "month",
    "sent",
    "accepted",
    "declined",
    "expired",
    "sent_cents",
    "accepted_cents",
    "conversion_bp",
)

report_quote_funnel = window_report(
    ReportSpec(
        "quote-funnel",
        without_client(quote_funnel),
        FUNNEL_COLUMNS,
        "no quotes were issued in this window",
        "Quotes issued month by month, with what became of them and at what rate.",
        "Write the months here as a delimited file.",
        footer=summed_footer("accepted", "quotes accepted", "months"),
    ),
    with_client=False,
)


RESPONSE_COLUMNS = ("client", "name", "decided", "waiting", "mean_days", "worst_days")

report_quote_response = window_report(
    ReportSpec(
        "quote-response",
        without_client(quote_response),
        RESPONSE_COLUMNS,
        "no quotes were issued in this window",
        "How long each client took to answer a quote, slowest first.",
        "Write the clients here as a delimited file.",
        footer=summed_footer("decided", "quotes decided", "clients"),
    ),
    with_client=False,
)


CONVERSION_COLUMNS = (
    "client",
    "name",
    "sent",
    "accepted",
    "declined",
    "expired",
    "sent_cents",
    "accepted_cents",
    "conversion_bp",
)

report_quote_conversion = window_report(
    ReportSpec(
        "quote-conversion",
        without_client(quote_conversion),
        CONVERSION_COLUMNS,
        "no quotes were issued in this window",
        "Quotes issued per client, and what each account did with them.",
        "Write the clients here as a delimited file.",
        footer=summed_footer("accepted", "quotes accepted", "clients"),
    ),
    with_client=False,
)


CONCESSION_COLUMNS = (
    "client",
    "name",
    "quotes",
    "lines",
    "catalog_cents",
    "quoted_cents",
    "concession_cents",
    "concession_bp",
)

report_quote_concession = window_report(
    ReportSpec(
        "quote-concession",
        quote_concession,
        CONCESSION_COLUMNS,
        "no quote was issued in this window",
        "What the quotes gave away against the catalog price of the same work.",
        "Write the concessions here as a delimited file.",
        client_help="Only this client's quotes.",
    )
)


LAG_COLUMNS = ("quote", "client", "name", "accepted_on", "invoice", "invoiced_on", "days")

report_quote_invoice_lag = window_report(
    ReportSpec(
        "quote-invoice-lag",
        quote_invoice_lag,
        LAG_COLUMNS,
        "no quote was accepted in this window",
        "How long each client waited between accepting a quote and being invoiced.",
        "Write the quotes here as a delimited file.",
        client_help="Only this client's quotes.",
    )
)


PRICE_GAP_COLUMNS = (
    "client",
    "name",
    "quotes",
    "quoted_cents",
    "invoiced_cents",
    "difference_cents",
    "difference_bp",
)

report_quote_price_gap = window_report(
    ReportSpec(
        "quote-price-gap",
        quote_price_gap,
        PRICE_GAP_COLUMNS,
        "no quote was billed in this window",
        "Whether the invoice billed what the quote promised, per client.",
        "Write the clients here as a delimited file.",
        client_help="Only this client's quotes.",
    )
)
