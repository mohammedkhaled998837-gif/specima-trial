"""Shared input validation used by every repository."""

from __future__ import annotations

import pytest

from specima.errors import InputError
from specima.store.validation import (
    clean_optional,
    require_identifier,
    require_int_in_range,
    require_text,
)


def test_require_text_trims_and_refuses_blank() -> None:
    assert require_text("  northline  ", "name") == "northline"
    with pytest.raises(InputError):
        require_text("   ", "name")
    with pytest.raises(InputError):
        require_text(5, "name")  # type: ignore[arg-type]


def test_require_identifier_upper_cases_and_bounds_the_length() -> None:
    assert require_identifier("nw-1", "code", minimum=2, maximum=16) == "NW-1"
    with pytest.raises(InputError):
        require_identifier("n w", "code", minimum=2, maximum=16)
    with pytest.raises(InputError):
        require_identifier("x", "code", minimum=2, maximum=16)


def test_require_int_in_range_checks_type_and_bounds() -> None:
    assert require_int_in_range(5, "terms", minimum=0, maximum=10) == 5
    with pytest.raises(InputError):
        require_int_in_range(11, "terms", minimum=0, maximum=10)
    with pytest.raises(InputError):
        require_int_in_range(True, "terms", minimum=0, maximum=10)


def test_clean_optional_keeps_absence_and_drops_blanks() -> None:
    assert clean_optional(None) is None
    assert clean_optional("  ") is None
    assert clean_optional("  note  ") == "note"
    with pytest.raises(InputError):
        clean_optional(5)  # type: ignore[arg-type]
