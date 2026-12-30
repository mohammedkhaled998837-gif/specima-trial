"""Typed errors with stable codes and one exit-code contract.

Every failure Hirebound raises on purpose is a subclass of
:class:`HireboundError`. The class carries three things the rest of the system
depends on:

* ``code`` -- a stable identifier such as ``HB-1003``. Codes are never
  renumbered or reused; a caller may branch on them.
* ``exit_status`` -- what the CLI process must return: ``0`` when the question
  was answered, ``1`` when the answer is negative or partial, ``2`` when the
  input or the environment cannot be used at all.
* ``context`` -- the structured facts about the failure (the reference that was
  missing, the two intervals that overlap) so callers do not have to parse
  prose.
"""

from typing import Any, TypeVar

EXIT_ANSWERED = 0
EXIT_NEGATIVE = 1
EXIT_UNUSABLE = 2


class HireboundError(Exception):
    """Base class for every deliberate failure."""

    code = "HB-0000"
    exit_status = EXIT_UNUSABLE
    default_message = "unexpected failure"

    def __init__(self, message: str | None = None, /, **context: Any) -> None:
        self.message = message if message else self.default_message
        self.context: dict[str, Any] = dict(context)
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        """Render the error the way ``--json`` output and logs carry it."""
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.context:
            error["context"] = dict(sorted(self.context.items()))
        return {"error": error}

    def __str__(self) -> str:
        if not self.context:
            return f"{self.code}: {self.message}"
        details = ", ".join(f"{key}={value!r}" for key, value in sorted(self.context.items()))
        return f"{self.code}: {self.message} ({details})"


# -- input the tool cannot use (exit 2) --------------------------------------


class UnusableInput(HireboundError):
    """A request or an environment the tool cannot act on: exit status 2.

    The concrete errors below add their own code and message; the status is the
    same for all of them, so it is declared once here.
    """


class RefusedAnswer(HireboundError):
    """A request the tool understood and refuses: exit status 1."""

    exit_status = EXIT_NEGATIVE


class InputError(UnusableInput):
    """A value the caller supplied cannot be understood."""

    code = "HB-1000"
    default_message = "invalid input"


class NotFoundError(UnusableInput):
    """A reference points at something that does not exist."""

    code = "HB-1001"
    default_message = "reference not found"


class DuplicateError(UnusableInput):
    """A record with the same natural key already exists."""

    code = "HB-1002"
    default_message = "record already exists"


class ConflictError(UnusableInput):
    """Two facts cannot both hold: overlapping hires, double bookings."""

    code = "HB-1003"
    default_message = "conflicting records"


class StateError(UnusableInput):
    """A state transition that the entity's machine does not allow."""

    code = "HB-1004"
    default_message = "illegal state transition"


class MoneyError(UnusableInput):
    """Money that cannot be represented exactly in cents."""

    code = "HB-1005"
    default_message = "invalid amount"


# -- negative or partial answers (exit 1) ------------------------------------


class RuleViolation(RefusedAnswer):
    """A business rule refuses the request; the request itself was well formed."""

    code = "HB-1100"
    default_message = "a business rule refuses this request"


class UnavailableAnswer(RefusedAnswer):
    """The question was valid and the answer is 'nothing available'."""

    code = "HB-1101"
    default_message = "nothing available for the requested period"


class PartialResult(RefusedAnswer):
    """Part of the work could not be done; what succeeded is reported as partial."""

    code = "HB-1102"
    default_message = "only part of the request could be completed"


# -- environment and storage (exit 2) ----------------------------------------


class StorageError(UnusableInput):
    """The database or a file on disk cannot be used."""

    code = "HB-2000"
    default_message = "storage failure"


class ConfigError(UnusableInput):
    """Configuration is missing, unreadable or contradictory."""

    code = "HB-2001"
    default_message = "invalid configuration"


class MigrationError(UnusableInput):
    """The schema history is broken and cannot be applied."""

    code = "HB-2002"
    default_message = "schema migration failed"


def exit_status_for(error: BaseException) -> int:
    """Map any exception to the exit status the CLI must return."""
    if isinstance(error, HireboundError):
        return error.exit_status
    return EXIT_UNUSABLE


T = TypeVar("T")


def require_found(value: T | None, message: str, **context: Any) -> T:
    """Return ``value`` or raise the documented not-found error.

    Lookups happen in the CLI and in the repositories, and every one of them has
    to answer the same way when the row is missing: ``HB-1001`` with the code the
    operator typed in the context, and exit status 1. One helper keeps the
    message shape and the status from drifting between them.
    """
    if value is None:
        raise NotFoundError(message, **context)
    return value
