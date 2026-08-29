"""Turning a :class:`SortConfig` into a new track order."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from rekordbox_playlist_sorter.config import SortConfig, SortLevel
from rekordbox_playlist_sorter.keys import key_sort_value


@dataclass(frozen=True)
class Entry:
    """A track's membership in a playlist, plus its computed group labels."""

    song: Any  # DjmdSongPlaylist
    content: Any  # DjmdContent
    original_track_no: int
    labels: tuple[str, ...]

    @property
    def title(self) -> str:
        return self.content.Title or self.content.FileNameL or f"<content {self.content.ID}>"


def _comparable(value: Any, level: SortLevel) -> Any:
    """Reduce a grouped value to something totally orderable within its level."""
    if level.field.kind == "key":
        return key_sort_value(value, level.key_order) if not isinstance(value, tuple) else value
    if isinstance(value, str):
        return value.casefold()
    return value


def _level_key(entry_value: Any, level: SortLevel, missing_last: bool) -> tuple[Any, ...]:
    """Build one level's sort key.

    Missing values are separated into their own leading rank so they never have
    to compare against a real value -- that keeps mixed types from colliding and
    keeps ``desc`` from flipping where blanks land.
    """
    grouped = level.grouping.apply(entry_value)
    if grouped is None:
        return (1 if missing_last else -1,)
    comparable = _comparable(grouped, level)
    return (0, _Reversed(comparable) if level.descending else comparable)


class _Reversed:
    """Inverts comparison for a value, so one level can descend independently."""

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value

    def __lt__(self, other: _Reversed) -> bool:
        return bool(other.value < self.value)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Reversed) and bool(self.value == other.value)


def build_entries(songs: list[Any], config: SortConfig) -> list[Entry]:
    """Attach each track's per-level group labels, for reporting."""
    entries = []
    for song in songs:
        content = song.Content
        labels = tuple(
            level.grouping.describe(level.field.extract(content)) if content is not None else "-"
            for level in config.levels
        )
        entries.append(Entry(song, content, song.TrackNo or 0, labels))
    return entries


def sort_entries(entries: list[Entry], config: SortConfig) -> list[Entry]:
    """Order *entries* according to *config*.

    The original position is the final tiebreaker, so the sort is stable and a
    re-run over an already-sorted playlist is a no-op.
    """
    missing_last = config.missing == "last"

    def key(entry: Entry) -> tuple[Any, ...]:
        parts: list[Any] = []
        for level in config.levels:
            value = level.field.extract(entry.content) if entry.content is not None else None
            parts.append(_level_key(value, level, missing_last))
        parts.append(entry.original_track_no)
        return tuple(parts)

    return sorted(entries, key=key)


@dataclass(frozen=True)
class PlaylistPlan:
    """The computed reordering for a single playlist."""

    path: str
    playlist_id: str
    ordered: list[Entry]

    @property
    def moves(self) -> list[tuple[Entry, int]]:
        """Entries whose position changes, paired with their new 1-based TrackNo."""
        return [
            (entry, index)
            for index, entry in enumerate(self.ordered, start=1)
            if entry.original_track_no != index
        ]

    @property
    def changed(self) -> bool:
        return bool(self.moves)
