"""Input validation shared by every repository.

The rules are here rather than copied into each store module because they must
be identical everywhere: a client code and a sample code are both "short
upper-case identifiers", and a contact email and a counterparty name are both
"optional text that is absent when blank". One home per rule.
"""

import re
from datetime import date, datetime

from specima.errors import InputError

IDENTIFIER_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]*$")


def require_text(value: str, field: str) -> str:
    """Trimmed text that must not be blank."""
    if not isinstance(value, str):
        raise InputError(f"{field} must be text", value=repr(value))
    cleaned = value.strip()
    if not cleaned:
        raise InputError(f"{field} must not be blank")
    return cleaned


def require_identifier(value: str, field: str, *, minimum: int, maximum: int) -> str:
    """A short upper-case identifier such as ``NW-1`` or ``NW-0001``."""
    cleaned = require_text(value, field).upper()
    if not IDENTIFIER_PATTERN.match(cleaned) or not minimum <= len(cleaned) <= maximum:
        raise InputError(
            f"{field} must be {minimum} to {maximum} upper-case letters, digits or dashes",
            value=value,
        )
    return cleaned


def require_int_in_range(value: int, field: str, *, minimum: int, maximum: int) -> int:
    """A whole number inside an inclusive range."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise InputError(f"{field} must be a whole number", value=repr(value))
    if not minimum <= value <= maximum:
        raise InputError(
            f"{field} is outside the supported range", value=value, minimum=minimum, maximum=maximum
        )
    return value


def clean_optional(value: str | None, field: str = "value") -> str | None:
    """Optional text: ``None`` stays ``None`` and blank becomes ``None``."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise InputError(f"{field} must be text", value=repr(value))
    cleaned = value.strip()
    return cleaned or None


def require_date_not_after(
    day: date, today: date, *, message: str, field: str, **context: object
) -> date:
    """A calendar day that has already happened, or a refusal naming both.

    The same question as :func:`require_not_after` asked of a date rather than an
    instant: a certificate, a collection or a payment carries a day, and a day in
    the future is just as wrong as an instant in the future.
    """
    if day > today:
        raise InputError(
            message,
            **{field: day.isoformat(), "today": today.isoformat()},
            **context,
        )
    return day


def require_not_after(
    instant: datetime, now: datetime, *, message: str, field: str, **context: object
) -> datetime:
    """An instant that has already happened, or a refusal naming both.

    Every rule of this shape asks the same question - is this timestamp in the future,
    and if so which one and compared with what - so it is asked here once. The message
    is the caller's, because what the timestamp means differs: a collection, a receipt,
    a payment.
    """
    if instant > now:
        raise InputError(
            message,
            **{field: instant.isoformat(), "now": now.isoformat()},
            **context,
        )
    return instant
