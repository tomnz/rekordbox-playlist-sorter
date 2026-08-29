"""Lightweight stand-ins for the pyrekordbox ORM rows.

The real objects need an encrypted SQLCipher database, so the unit tests build
duck-typed doubles exposing only the attributes the code actually reads.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from typing import Any

import pytest


def make_content(**kwargs: Any) -> SimpleNamespace:
    """A DjmdContent double. BPM is given in real BPM and scaled x100 like RB."""
    bpm = kwargs.pop("bpm", None)
    key = kwargs.pop("key", None)
    defaults: dict[str, Any] = {
        "ID": kwargs.pop("id", "c1"),
        "BPM": round(bpm * 100) if bpm is not None else 0,
        "Key": SimpleNamespace(ScaleName=key) if key else None,
        "Rating": kwargs.pop("rating", 0),
        "StockDate": kwargs.pop("stock_date", ""),
        "DateCreated": kwargs.pop("date_created", ""),
        "ReleaseDate": "",
        "created_at": kwargs.pop("created_at", None),
        "ReleaseYear": kwargs.pop("year", 0),
        "Length": kwargs.pop("length", 0),
        "BitRate": 0,
        "DJPlayCount": 0,
        "Title": kwargs.pop("title", "Untitled"),
        "FileNameL": kwargs.pop("filename", "untitled.mp3"),
        "Commnt": "",
        "ColorID": "0",
        "Artist": SimpleNamespace(Name=kwargs.pop("artist", None)),
        "Album": SimpleNamespace(Name=None),
        "Genre": SimpleNamespace(Name=kwargs.pop("genre", None)),
        "Label": SimpleNamespace(Name=None),
        "Remixer": SimpleNamespace(Name=None),
        "Composer": SimpleNamespace(Name=None),
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def make_song(content: SimpleNamespace, track_no: int) -> SimpleNamespace:
    """A DjmdSongPlaylist double."""
    return SimpleNamespace(
        ID=f"s{track_no}", ContentID=content.ID, TrackNo=track_no, Content=content
    )


def make_playlist_row(
    pid: str, name: str, parent: str = "root", attribute: int = 0
) -> SimpleNamespace:
    """A DjmdPlaylist double."""
    return SimpleNamespace(ID=pid, Name=name, ParentID=parent, Attribute=attribute)


@pytest.fixture
def date() -> type[dt.date]:
    return dt.date


class FakeDatabase:
    """A stand-in for Rekordbox6Database covering only what rekordbox_playlist_sorter calls."""

    def __init__(self, playlists: list[Any], songs: dict[str, list[Any]]) -> None:
        self._playlists = playlists
        self._songs = songs
        self.committed = False
        self.closed = False
        self.moves: list[tuple[str, str, int]] = []

    def get_playlist(self) -> Any:
        return SimpleNamespace(all=lambda: self._playlists)

    def get_playlist_songs(self, PlaylistID: str) -> Any:
        return SimpleNamespace(all=lambda: list(self._songs.get(PlaylistID, [])))

    def move_song_in_playlist(self, playlist: str, song: Any, new_track_no: int) -> None:
        self.moves.append((playlist, song.ID, new_track_no))
        song.TrackNo = new_track_no

    def commit(self) -> None:
        self.committed = True

    def close(self) -> None:
        self.closed = True
