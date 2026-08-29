"""Track properties that can be sorted on.

Names follow the Rekordbox browser columns so a config reads the way the
library looks on screen. Lookup ignores case, spaces, underscores and hyphens,
so ``DateAdded``, ``Date Added`` and ``date_added`` are the same property, and
common alternative names are registered as aliases.

Every extractor returns either a comparable value or ``None`` for "missing",
which the sorter places according to the ``missing`` setting.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Any, Final, NamedTuple

from rekordbox_playlist_sorter.keys import parse_key

#: ``DjmdContent.FileType`` codes, derived by correlating the column against
#: file extensions in a real library.
FILE_TYPES: Final[dict[int, str]] = {
    1: "mp3",
    3: "mp4",
    4: "m4a",
    5: "flac",
    11: "wav",
    12: "aiff",
}


class ColorValue(NamedTuple):
    """A Rekordbox colour label.

    Ordered by the ``SortKey`` Rekordbox itself assigns (Pink, Red, Orange,
    Yellow, Green, Aqua, Blue, Purple) rather than by the colour's name or its
    opaque row ID, so sorting matches the order shown in the app.
    """

    sort_key: int
    name: str

    def __str__(self) -> str:
        return self.name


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
    """Treat 0 and blank as missing -- Rekordbox stores "unset" as 0, not NULL."""
    return value if value else None


def _colour(content: Any) -> ColorValue | None:
    colour = getattr(content, "Color", None)
    if colour is None:
        return None
    name = getattr(colour, "Commnt", None)
    if not name:
        return None
    return ColorValue(int(getattr(colour, "SortKey", 0) or 0), name)


def _file_type(content: Any) -> str | None:
    code = getattr(content, "FileType", None)
    if not code:
        return None
    return FILE_TYPES.get(int(code), f"type{int(code)}")


def normalise(name: str) -> str:
    """Reduce a property name to its lookup key: lowercase, alphanumerics only."""
    return re.sub(r"[^a-z0-9]", "", name.strip().lower())


@dataclass(frozen=True)
class Field:
    """A sortable track property."""

    name: str
    extract: Callable[[Any], Any]
    kind: str  # "number" | "date" | "text" | "key"
    description: str
    aliases: tuple[str, ...] = dataclass_field(default_factory=tuple)


#: Canonical properties, keyed by normalised name.
FIELDS: Final[dict[str, Field]] = {}
#: Normalised alias -> normalised canonical name.
_ALIASES: Final[dict[str, str]] = {}


def _register(
    name: str,
    kind: str,
    description: str,
    extract: Callable[[Any], Any],
    aliases: tuple[str, ...] = (),
) -> None:
    key = normalise(name)
    FIELDS[key] = Field(name, extract, kind, description, aliases)
    for alias in aliases:
        _ALIASES[normalise(alias)] = key


# --- Mix-critical ------------------------------------------------------------
# BPM is stored as an integer scaled by 100 (12400 == 124.00 BPM).
_register(
    "BPM", "number", "Tempo in BPM.", lambda c: _positive(c.BPM) and c.BPM / 100.0, ("Tempo",)
)
_register(
    "Key",
    "key",
    "Musical key. Camelot, Open Key and classical notation are all normalised.",
    lambda c: parse_key(getattr(c.Key, "ScaleName", None)),
    ("Tone",),
)
_register(
    "Rating",
    "number",
    "Star rating 1-5. Unrated tracks count as missing.",
    lambda c: _positive(c.Rating),
    ("Stars",),
)
_register(
    "Color",
    "text",
    "Colour label, ordered as Rekordbox orders it.",
    _colour,
    ("Colour", "ColorLabel"),
)
_register(
    "Comments",
    "text",
    "Comment field.",
    lambda c: c.Commnt or None,
    ("Comment", "Commnt", "MyTagComment"),
)

# --- Text --------------------------------------------------------------------
_register(
    "Title",
    "text",
    "Track title.",
    lambda c: c.Title or None,
    ("Name", "TrackName", "TrackTitle", "SongTitle"),
)
_register("Artist", "text", "Artist name.", lambda c: _related(c, "Artist"))
_register("Album", "text", "Album name.", lambda c: _related(c, "Album"), ("AlbumTitle",))
_register("Genre", "text", "Genre name.", lambda c: _related(c, "Genre"))
_register("Label", "text", "Record label.", lambda c: _related(c, "Label"), ("RecordLabel",))
_register("Remixer", "text", "Remixer name.", lambda c: _related(c, "Remixer"))
_register("Composer", "text", "Composer name.", lambda c: _related(c, "Composer"))
_register(
    "OriginalArtist",
    "text",
    "Original artist, when tagged.",
    lambda c: _related(c, "OrgArtist"),
    ("OrgArtist",),
)
_register("Lyricist", "text", "Lyricist, when tagged.", lambda c: c.Lyricist or None)
_register(
    "Subtitle",
    "text",
    "Subtitle, e.g. 'Original Mix' or 'Extended Mix'.",
    lambda c: c.Subtitle or None,
    ("Mix", "MixName"),
)

# --- Dates -------------------------------------------------------------------
_register(
    "DateAdded",
    "date",
    "Date the track was added to the library. Matches the Rekordbox column.",
    lambda c: _date(c.StockDate),
    ("StockDate", "Added"),
)
_register(
    "DateCreated",
    "date",
    "Creation date of the file on disk.",
    lambda c: _date(c.DateCreated),
    ("FileDate",),
)
_register(
    "DateAddedExact",
    "date",
    "Database row insert time. On a migrated library this is a bulk-import "
    "timestamp, so it is near-unique and rarely what you want.",
    lambda c: c.created_at,
    ("CreatedAt",),
)
_register("ReleaseDate", "date", "Release date, when tagged.", lambda c: _date(c.ReleaseDate))
_register("Year", "number", "Release year.", lambda c: _positive(c.ReleaseYear), ("ReleaseYear",))

# --- Numeric / file ----------------------------------------------------------
_register(
    "Time",
    "number",
    "Track length in seconds.",
    lambda c: _positive(c.Length),
    ("Duration", "Length", "TrackTime"),
)
_register(
    "PlayCount",
    "number",
    "Times played in Rekordbox. Never-played counts as 0.",
    lambda c: c.DJPlayCount or 0,
    ("DJPlayCount", "Plays"),
)
_register(
    "TrackNumber",
    "number",
    "Track number within its album.",
    lambda c: _positive(c.TrackNo),
    ("TrackNo", "Track"),
)
_register(
    "DiscNumber",
    "number",
    "Disc number within its album.",
    lambda c: _positive(c.DiscNo),
    ("DiscNo", "Disc"),
)
_register("BitRate", "number", "Bitrate in kbps.", lambda c: _positive(c.BitRate))
_register("BitDepth", "number", "Bit depth in bits.", lambda c: _positive(c.BitDepth))
_register("SampleRate", "number", "Sample rate in Hz.", lambda c: _positive(c.SampleRate))
_register("FileSize", "number", "File size in bytes.", lambda c: _positive(c.FileSize), ("Size",))
_register("FileType", "text", "File format, e.g. mp3, wav, flac.", _file_type, ("Format", "Kind"))
_register("FileName", "text", "File name on disk.", lambda c: c.FileNameL or None)
_register(
    "FilePath",
    "text",
    "Full path to the file on disk.",
    lambda c: c.FolderPath or None,
    ("FolderPath", "Location", "Path"),
)
_register("ISRC", "text", "ISRC recording identifier, when tagged.", lambda c: c.ISRC or None)


def all_fields() -> list[Field]:
    """Every canonical property, in name order."""
    return sorted(FIELDS.values(), key=lambda f: f.name.lower())


def get_field(name: str) -> Field:
    """Look up a property by canonical name or alias.

    Lookup ignores case and separators, so "Date Added" and "date_added" both
    resolve.
    """
    key = normalise(name)
    if key in FIELDS:
        return FIELDS[key]
    if key in _ALIASES:
        return FIELDS[_ALIASES[key]]
    known = ", ".join(f.name for f in all_fields())
    raise KeyError(f"unknown property {name!r}. Known properties: {known}")
