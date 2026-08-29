from __future__ import annotations

import pytest

from rekordbox_playlist_sorter.keys import Camelot, key_sort_value, parse_key


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("8A", Camelot(8, False)),
        ("12B", Camelot(12, True)),
        ("1a", Camelot(1, False)),
        (" 5A ", Camelot(5, False)),
        # Classical minor, including every value present in a real library.
        ("Am", Camelot(8, False)),
        ("Dm", Camelot(7, False)),
        ("Cm", Camelot(5, False)),
        ("Em", Camelot(9, False)),
        ("Fm", Camelot(4, False)),
        ("Gm", Camelot(6, False)),
        ("Bm", Camelot(10, False)),
        ("Ebm", Camelot(2, False)),
        ("Dbm", Camelot(12, False)),
        # Enharmonic spellings agree.
        ("D#m", Camelot(2, False)),
        ("C#m", Camelot(12, False)),
        ("F#m", Camelot(11, False)),
        ("Gbm", Camelot(11, False)),
        # Classical major.
        ("C", Camelot(8, True)),
        ("A", Camelot(11, True)),
        ("Db", Camelot(3, True)),
        ("C major", Camelot(8, True)),
        ("A minor", Camelot(8, False)),
        # Open Key: 1d is C major, which is Camelot 8B.
        ("1d", Camelot(8, True)),
        ("1m", Camelot(8, False)),
        ("5d", Camelot(12, True)),
        ("6d", Camelot(1, True)),
    ],
)
def test_parse_key(text: str, expected: Camelot) -> None:
    assert parse_key(text) == expected


@pytest.mark.parametrize("text", [None, "", "   ", "nonsense", "13A", "0A", "H#m"])
def test_parse_key_rejects_junk(text: str | None) -> None:
    assert parse_key(text) is None


def test_camelot_str_roundtrip() -> None:
    assert str(parse_key("Am")) == "8A"
    assert str(parse_key("Db")) == "3B"


def test_camelot_order_walks_the_wheel() -> None:
    keys = ["12A", "1B", "1A", "2A", "12B"]
    ordered = sorted(keys, key=lambda k: key_sort_value(parse_key(k), "camelot"))
    assert ordered == ["1A", "1B", "2A", "12A", "12B"]


def test_by_mode_order_groups_minor_then_major() -> None:
    keys = ["1B", "12A", "1A", "2B"]
    ordered = sorted(keys, key=lambda k: key_sort_value(parse_key(k), "by_mode"))
    assert ordered == ["1A", "12A", "1B", "2B"]


def test_numeric_not_lexical() -> None:
    """The bug this guards: '12A' sorts before '3A' as a plain string."""
    ordered = sorted(["12A", "3A"], key=lambda k: key_sort_value(parse_key(k), "camelot"))
    assert ordered == ["3A", "12A"]
