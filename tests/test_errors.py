"""The error contract: stable codes, exit statuses and structured context."""

from __future__ import annotations

import inspect

import pytest

from specima import errors
from specima.errors import (
    EXIT_NEGATIVE,
    EXIT_UNUSABLE,
    ConflictError,
    InputError,
    NotFoundError,
    RuleViolation,
    SpecimaError,
    StateError,
    exit_status_for,
)


def test_every_error_class_has_a_unique_code() -> None:
    classes = [
        obj
        for _, obj in inspect.getmembers(errors, inspect.isclass)
        if issubclass(obj, SpecimaError)
        and obj is not SpecimaError
        and "code" in obj.__dict__  # the abstract bases carry no code of their own
    ]
    assert len(classes) >= 10
    codes = [cls.code for cls in classes]
    assert len(codes) == len(set(codes)), f"duplicate error codes: {codes}"


def test_error_codes_follow_the_numbering_scheme() -> None:
    assert SpecimaError.code == "SP-0000"
    assert InputError.code == "SP-1000"
    assert RuleViolation.code == "SP-1100"
    assert errors.StorageError.code == "SP-2000"
    for name in ("InputError", "NotFoundError", "ConflictError", "StateError", "MoneyError"):
        assert getattr(errors, name).code.startswith("SP-1")


def test_exit_statuses_split_input_from_answers() -> None:
    assert InputError("bad").exit_status == EXIT_UNUSABLE
    assert NotFoundError("gone").exit_status == EXIT_UNUSABLE
    assert ConflictError("overlap").exit_status == EXIT_UNUSABLE
    assert StateError("nope").exit_status == EXIT_UNUSABLE
    assert RuleViolation("refused").exit_status == EXIT_NEGATIVE
    assert errors.UnavailableAnswer("none").exit_status == EXIT_NEGATIVE
    assert errors.PartialResult("some").exit_status == EXIT_NEGATIVE


def test_default_message_is_used_when_none_is_given() -> None:
    error = ConflictError()
    assert error.message == "conflicting records"
    assert str(error) == "SP-1003: conflicting records"


def test_context_is_rendered_sorted_and_quoted() -> None:
    error = StateError("cannot release", contract="C-7", state="closed")
    assert error.to_dict() == {
        "error": {
            "code": "SP-1004",
            "message": "cannot release",
            "context": {"contract": "C-7", "state": "closed"},
        }
    }
    assert str(error) == "SP-1004: cannot release (contract='C-7', state='closed')"


def test_error_without_context_has_no_context_key() -> None:
    assert InputError("nope").to_dict() == {"error": {"code": "SP-1000", "message": "nope"}}


def test_exit_status_for_maps_foreign_exceptions_to_unusable() -> None:
    assert exit_status_for(InputError("x")) == EXIT_UNUSABLE
    assert exit_status_for(RuleViolation("x")) == EXIT_NEGATIVE
    assert exit_status_for(ValueError("x")) == EXIT_UNUSABLE
    assert exit_status_for(KeyError("x")) == EXIT_UNUSABLE


def test_errors_are_exceptions_with_the_message_as_their_argument() -> None:
    error = NotFoundError("no asset", code_value="EXC-9")
    assert isinstance(error, Exception)
    assert error.args == ("no asset",)
    with pytest.raises(SpecimaError):
        raise error


def test_module_exposes_its_public_names() -> None:
    for name in (
        "SpecimaError",
        "InputError",
        "NotFoundError",
        "DuplicateError",
        "ConflictError",
        "StateError",
        "MoneyError",
        "RuleViolation",
        "UnavailableAnswer",
        "PartialResult",
        "StorageError",
        "ConfigError",
        "MigrationError",
        "exit_status_for",
    ):
        assert hasattr(errors, name), name
    assert errors.EXIT_ANSWERED == 0
    assert errors.exit_status_for(RuleViolation()) == EXIT_NEGATIVE
