"""Records: the frozen value objects the store hands back.

Every record in Specima is a frozen dataclass whose public form is its own
fields. Writing that `as_dict` out by hand in twelve classes is twelve places to
forget a field when the record grows, so the base class derives it from the
dataclass fields instead: a record cannot serialise a stale shape.
"""

import dataclasses
from typing import Any, TypeVar, cast

from typing_extensions import dataclass_transform

T = TypeVar("T")


@dataclass_transform(frozen_default=True, kw_only_default=False)
def record(cls: type[T]) -> type[T]:
    """Mark a class as a record: a frozen dataclass with slots.

    Frozen because a value that came back from the store is history, and slotted
    because a laboratory reads hundreds of thousands of them. Declaring it once
    means a record cannot be created half-frozen by mistake, and a new record
    cannot quietly disagree with the rest about being immutable.
    """
    # slots=True builds a replacement class; cast keeps the caller's own type.
    return cast(type[T], dataclasses.dataclass(frozen=True, slots=True)(cls))


class Record:
    """A frozen dataclass that serialises as its own fields."""

    def as_dict(self) -> dict[str, Any]:
        """The record as a plain dictionary, one key per declared field."""
        return {field.name: getattr(self, field.name) for field in dataclasses.fields(self)}  # type: ignore[arg-type]
