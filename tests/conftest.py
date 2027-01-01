"""Fixtures shared by more than one test module.

The store tests that drive a laboratory share one database and one set of helpers;
they live in `lab_setup` and are registered here so pytest hands the same fixture to
every module that asks for it.
"""

from __future__ import annotations

from desk_day import desk_day
from lab_setup import database

__all__ = ["database", "desk_day"]
