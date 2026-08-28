"""Track properties that can be sorted on.

Names follow what Rekordbox shows in its browser columns, so a config reads the
way the library looks on screen. Every extractor returns either a comparable
value or ``None`` for "missing", which the sorter places according to the
``missing`` setting.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from rbsorter.keys import parse_key


def _date(value: str | None) -> dt.date | None:
    """Parse Rekordbox's ``YYYY-MM-DD`` strings, tolerating blanks."""
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _related(obj: Any, attr: str) -> str | None:
    """Read ``.Name`` off a related row (artist, genre, ...) if it is present."""
    rel = getattr(obj, attr, None)
    name = getattr(rel, "Name", None) if rel is not None else None
    return name or None


def _positive(value: Any) -> Any | None:
    """Treat 0 as missing -- Rekordbox stores unset numerics as 0, not NULL."""
    return value if value else None


@dataclass(frozen=True)
class Field:
    """A sortable track property."""

    name: str
    extract: Callable[[Any], Any]
    kind: str  # "number" | "date" | "text" | "key"
    description: str


#: Registry of supported properties, keyed by lowercased name.
FIELDS: Final[dict[str, Field]] = {}


def _register(name: str, kind: str, description: str, extract: Callable[[Any], Any]) -> None:
    FIELDS[name.lower()] = Field(name, extract, kind, description)


# BPM is stored as an integer scaled by 100 (12400 == 124.00 BPM).
_register("BPM", "number", "Tempo in BPM.", lambda c: _positive(c.BPM) and c.BPM / 100.0)
_register(
    "Key",
    "key",
    "Musical key, normalised to the Camelot wheel.",
    lambda c: parse_key(getattr(c.Key, "ScaleName", None)),
)
_register("Rating", "number", "Star rating, 0-5.", lambda c: c.Rating)
_register(
    "DateAdded",
    "date",
    "Date the track was added to the library (StockDate).",
    lambda c: _date(c.StockDate),
)
_register(
    "DateCreated", "date", "Creation date of the file on disk.", lambda c: _date(c.DateCreated)
)
_register(
    "DateAddedExact",
    "date",
    "Database row insert time. Usually a bulk-import timestamp -- rarely what you want.",
    lambda c: c.created_at,
)
_register("ReleaseDate", "date", "Release date, when tagged.", lambda c: _date(c.ReleaseDate))
_register("Year", "number", "Release year.", lambda c: _positive(c.ReleaseYear))
_register("Time", "number", "Track length in seconds.", lambda c: _positive(c.Length))
_register("BitRate", "number", "Bitrate in kbps.", lambda c: _positive(c.BitRate))
_register("PlayCount", "number", "Number of times played in Rekordbox.", lambda c: c.DJPlayCount)
_register("Title", "text", "Track title.", lambda c: c.Title or None)
_register("Artist", "text", "Artist name.", lambda c: _related(c, "Artist"))
_register("Album", "text", "Album name.", lambda c: _related(c, "Album"))
_register("Genre", "text", "Genre name.", lambda c: _related(c, "Genre"))
_register("Label", "text", "Record label.", lambda c: _related(c, "Label"))
_register("Remixer", "text", "Remixer name.", lambda c: _related(c, "Remixer"))
_register("Composer", "text", "Composer name.", lambda c: _related(c, "Composer"))
_register("Comments", "text", "Comment field.", lambda c: c.Commnt or None)
_register("FileName", "text", "File name on disk.", lambda c: c.FileNameL or None)
_register("Color", "text", "Colour label.", lambda c: _positive(c.ColorID))


def get_field(name: str) -> Field:
    """Look up a field by name, case-insensitively."""
    field = FIELDS.get(name.strip().lower())
    if field is None:
        known = ", ".join(sorted(f.name for f in FIELDS.values()))
        raise KeyError(f"unknown property {name!r}. Known properties: {known}")
    return field
