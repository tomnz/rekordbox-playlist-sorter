"""Musical key normalisation.

Rekordbox stores a track's key as a free-text ``ScaleName`` on :class:`DjmdKey`,
and the notation depends on the display mode the user analysed with. A single
library can contain a mix of them -- this module normalises all of them onto the
Camelot wheel so they can be ordered sensibly.

``DjmdKey.Seq`` is ``None`` for every row in practice, so it cannot be used.
"""

from __future__ import annotations

import re
from typing import Final, NamedTuple


class Camelot(NamedTuple):
    """A position on the Camelot wheel: number 1-12 and mode A (minor) / B (major)."""

    number: int
    is_major: bool

    def __str__(self) -> str:
        return f"{self.number}{'B' if self.is_major else 'A'}"


#: Classical pitch names -> Camelot number, for major keys.
_MAJOR: Final[dict[str, int]] = {
    "B": 1,
    "F#": 2,
    "GB": 2,
    "DB": 3,
    "C#": 3,
    "AB": 4,
    "G#": 4,
    "EB": 5,
    "D#": 5,
    "BB": 6,
    "A#": 6,
    "F": 7,
    "C": 8,
    "G": 9,
    "D": 10,
    "A": 11,
    "E": 12,
}

#: Classical pitch names -> Camelot number, for minor keys.
_MINOR: Final[dict[str, int]] = {
    "AB": 1,
    "G#": 1,
    "EB": 2,
    "D#": 2,
    "BB": 3,
    "A#": 3,
    "F": 4,
    "C": 5,
    "G": 6,
    "D": 7,
    "A": 8,
    "E": 9,
    "B": 10,
    "F#": 11,
    "GB": 11,
    "DB": 12,
    "C#": 12,
}

_CAMELOT_RE: Final = re.compile(r"^(\d{1,2})\s*([AB])$", re.IGNORECASE)
_OPENKEY_RE: Final = re.compile(r"^(\d{1,2})\s*([MD])$", re.IGNORECASE)
_CLASSICAL_RE: Final = re.compile(r"^([A-G][#B]?)\s*(.*)$", re.IGNORECASE)

#: Suffixes that mark a classical key name as minor.
_MINOR_SUFFIXES: Final = frozenset({"M", "MIN", "MINOR", "-", "MOLL"})
#: Suffixes that mark a classical key name as major (the empty string included).
_MAJOR_SUFFIXES: Final = frozenset({"", "MAJ", "MAJOR", "D", "DUR"})


def parse_key(scale_name: str | None) -> Camelot | None:
    """Normalise a Rekordbox ``ScaleName`` to a :class:`Camelot` position.

    Accepts Camelot (``8A``), Open Key (``1m``), and classical notation
    (``Am``, ``F#m``, ``Db``, ``C major``). Returns ``None`` when the value is
    empty or cannot be understood.

    >>> parse_key("8A"), parse_key("Am"), parse_key("1d")
    (Camelot(number=8, is_major=False), Camelot(number=8, is_major=False), Camelot(number=8, is_major=True))
    """
    if not scale_name:
        return None
    text = scale_name.strip()
    if not text:
        return None

    if m := _CAMELOT_RE.match(text):
        number = int(m.group(1))
        if 1 <= number <= 12:
            return Camelot(number, m.group(2).upper() == "B")
        return None

    # Open Key runs a fifth-cycle offset from Camelot: 1d == C major == 8B.
    if m := _OPENKEY_RE.match(text):
        number = int(m.group(1))
        if 1 <= number <= 12:
            return Camelot((number + 6) % 12 + 1, m.group(2).upper() == "D")
        return None

    if m := _CLASSICAL_RE.match(text):
        pitch = m.group(1).upper()
        suffix = m.group(2).strip().upper().replace(" ", "")
        if suffix in _MINOR_SUFFIXES:
            minor = _MINOR.get(pitch)
            return None if minor is None else Camelot(minor, is_major=False)
        if suffix in _MAJOR_SUFFIXES:
            major = _MAJOR.get(pitch)
            return None if major is None else Camelot(major, is_major=True)
    return None


def key_sort_value(key: Camelot | None, order: str) -> tuple[int, int]:
    """Return a sort tuple for *key* under the given *order*.

    ``camelot`` walks the wheel (1A, 1B, 2A, 2B, ... 12B) so neighbours are
    harmonically compatible. ``by_mode`` keeps one mode together
    (1A ... 12A, then 1B ... 12B).
    """
    if key is None:
        return (0, 0)
    if order == "by_mode":
        return (int(key.is_major), key.number)
    return (key.number, int(key.is_major))
