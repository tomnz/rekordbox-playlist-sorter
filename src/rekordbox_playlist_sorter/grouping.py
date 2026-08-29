"""Quantisation of sort keys.

A multi-level sort is pointless if the top level almost never ties: no two
tracks share a BPM of exactly 124.03, so a second level on Key would never get
a say. Grouping coarsens a level deliberately -- bucket BPM into tens, dates
into months -- so that lower levels break the ties within each bucket.

Grouping never creates playlists. It only changes the value a level compares on.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from typing import Any

from rekordbox_playlist_sorter.keys import Camelot


class Grouping:
    """Base class: map a raw property value onto a coarser comparable value."""

    def apply(self, value: Any) -> Any:
        raise NotImplementedError

    def describe(self, value: Any) -> str:
        """Human-readable label for the bucket *value* falls into.

        Missing values render as "-" so a blank is never confused with a real
        value spelled "None".
        """
        grouped = self.apply(value)
        return "-" if grouped is None else str(grouped)


@dataclass(frozen=True)
class Exact(Grouping):
    """No quantisation -- compare the raw value. The default."""

    def apply(self, value: Any) -> Any:
        return value


@dataclass(frozen=True)
class Divisor(Grouping):
    """Bucket a number into fixed-width bands, e.g. BPM into tens."""

    size: float
    offset: float = 0.0

    def apply(self, value: Any) -> Any:
        if value is None:
            return None
        return math.floor((float(value) - self.offset) / self.size)

    def describe(self, value: Any) -> str:
        bucket = self.apply(value)
        if bucket is None:
            return "-"
        low = bucket * self.size + self.offset
        return f"{_num(low)}-{_num(low + self.size)}"


@dataclass(frozen=True)
class DatePart(Grouping):
    """Truncate a date to year, month, or day precision."""

    precision: str  # "year" | "month" | "day"

    def apply(self, value: Any) -> Any:
        if value is None:
            return None
        date = value.date() if isinstance(value, dt.datetime) else value
        if self.precision == "year":
            return (date.year,)
        if self.precision == "month":
            return (date.year, date.month)
        return (date.year, date.month, date.day)

    def describe(self, value: Any) -> str:
        parts = self.apply(value)
        if parts is None:
            return "-"
        return "-".join(f"{p:02d}" if i else str(p) for i, p in enumerate(parts))


@dataclass(frozen=True)
class Ranges(Grouping):
    """Bucket a number by explicit boundaries.

    ``bounds: [90, 110, 128]`` yields four buckets: ``<90``, ``90-110``,
    ``110-128``, and ``>=128``. Boundaries are lower-inclusive.
    """

    bounds: tuple[float, ...]

    def apply(self, value: Any) -> Any:
        if value is None:
            return None
        number = float(value)
        # Small, ordered bound lists -- a linear scan is clearer than bisect here.
        for index, bound in enumerate(self.bounds):
            if number < bound:
                return index
        return len(self.bounds)

    def describe(self, value: Any) -> str:
        index = self.apply(value)
        if index is None:
            return "-"
        if index == 0:
            return f"<{_num(self.bounds[0])}"
        if index == len(self.bounds):
            return f">={_num(self.bounds[-1])}"
        return f"{_num(self.bounds[index - 1])}-{_num(self.bounds[index])}"


@dataclass(frozen=True)
class KeyGrouping(Grouping):
    """Group musical keys by their Camelot number, or by mode (major/minor)."""

    mode: str  # "number" | "mode"

    def apply(self, value: Any) -> Any:
        if value is None:
            return None
        assert isinstance(value, Camelot)
        return (value.number,) if self.mode == "number" else (value.is_major,)

    def describe(self, value: Any) -> str:
        if value is None:
            return "-"
        assert isinstance(value, Camelot)
        if self.mode == "number":
            return str(value.number)
        return "major" if value.is_major else "minor"


def _num(value: float) -> str:
    """Render a bound without a trailing ``.0``."""
    return str(int(value)) if float(value).is_integer() else str(value)
