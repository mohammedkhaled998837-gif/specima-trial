"""Identifiers.

Every record Specima creates gets an identifier that is unique without a central
counter, sorts by creation time and reads well in a support call: a
26-character Crockford base32 ULID (48 bits of millisecond timestamp, 80 bits of
randomness) behind a short type prefix, so ``smp_01KQ3W8F5M...`` says "sample"
and sorts after every sample registered before it.

Prefixes are a closed set. An undeclared prefix is a programming error, and
:func:`validate_id` refuses it rather than letting a typo open a second
namespace.
"""

import os
from collections.abc import Callable

from specima.clock import Clock
from specima.errors import InputError

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
TIMESTAMP_CHARS = 10
RANDOM_CHARS = 16
BODY_LENGTH = TIMESTAMP_CHARS + RANDOM_CHARS
PREFIXES: dict[str, str] = {
    "clt": "client",
    "ctc": "client contact",
    "sit": "site",
    "prm": "permit limit",
    "ana": "analyte",
    "mth": "method",
    "ins": "instrument",
    "pan": "panel",
    "mta": "method analyte",
    "prl": "price list",
    "pli": "price list item",
    "pln": "payment plan",
    "alq": "aliquot",
    "hex": "hold extension",
    "smp": "sample",
    "cnt": "container",
    "cst": "custody event",
    "tst": "ordered test",
    "run": "analytical run",
    "qcm": "qc material",
    "qcr": "qc result",
    "ctl": "control limit",
    "res": "result",
    "inv": "invoice",
    "pay": "payment",
    "rfd": "payment refund",
    "crn": "credit note",
    "qte": "quote",
    "qtl": "quote line",
    "aud": "audit entry",
    "rmd": "invoice reminder",
    "mnt": "maintenance window",
}


def new_id(
    prefix: str,
    *,
    clock: Clock,
    random_source: Callable[[int], bytes] = os.urandom,
) -> str:
    """Build a new identifier for one record type."""
    _require_prefix(prefix)
    milliseconds = int(clock.now().timestamp() * 1000)
    if milliseconds < 0 or milliseconds >= 1 << 48:
        raise InputError("clock is outside the identifier range", milliseconds=milliseconds)
    return f"{prefix}_{_encode(milliseconds, TIMESTAMP_CHARS)}{_encode_random(random_source)}"


def validate_id(prefix: str, value: str) -> str:
    """Check that ``value`` is a well-formed identifier of type ``prefix``."""
    _require_prefix(prefix)
    if not isinstance(value, str):
        raise InputError("identifier must be text", value=repr(value))
    head, _, body = value.partition("_")
    if head != prefix:
        raise InputError(
            "identifier has the wrong type prefix", expected=prefix, received=head or value
        )
    if len(body) != BODY_LENGTH or any(char not in CROCKFORD for char in body):
        raise InputError("identifier body is not a ULID", value=value)
    return value


def timestamp_of(value: str) -> int:
    """Recover the millisecond timestamp embedded in an identifier."""
    _, _, body = value.partition("_")
    if len(body) != BODY_LENGTH:
        raise InputError("identifier body is not a ULID", value=value)
    return _decode(body[:TIMESTAMP_CHARS])


def _require_prefix(prefix: str) -> None:
    if prefix not in PREFIXES:
        raise InputError("unknown identifier prefix", prefix=prefix, known=sorted(PREFIXES))


def _encode(number: int, length: int) -> str:
    digits = []
    for _ in range(length):
        number, remainder = divmod(number, 32)
        digits.append(CROCKFORD[remainder])
    return "".join(reversed(digits))


def _decode(text: str) -> int:
    number = 0
    for char in text:
        number = number * 32 + CROCKFORD.index(char)
    return number


def _encode_random(random_source: Callable[[int], bytes]) -> str:
    raw = random_source(10)
    if not isinstance(raw, bytes) or len(raw) != 10:
        raise InputError("random source must return ten bytes")
    return _encode(int.from_bytes(raw, "big"), RANDOM_CHARS)
