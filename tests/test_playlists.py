from __future__ import annotations

import pytest

from rekordbox_playlist_sorter.playlists import build_tree, matches, select
from tests.conftest import make_playlist_row

ROWS = [
    make_playlist_row("1", "Vibe", attribute=1),
    make_playlist_row("2", "Golden Hour", parent="1"),
    make_playlist_row("3", "Late Night", parent="1"),
    make_playlist_row("4", "Deep", parent="1", attribute=1),
    make_playlist_row("5", "Deeper Still", parent="4"),
    make_playlist_row("6", "Bass", attribute=1),
    make_playlist_row("7", "Trap", parent="6"),
    make_playlist_row("8", "Smart One", parent="1", attribute=4),
]


def test_build_tree_makes_paths() -> None:
    paths = {n.id: n.path for n in build_tree(ROWS)}
    assert paths["2"] == "Vibe/Golden Hour"
    assert paths["5"] == "Vibe/Deep/Deeper Still"
    assert paths["1"] == "Vibe"


@pytest.mark.parametrize(
    ("path", "pattern", "expected"),
    [
        ("Vibe/Golden Hour", "Vibe/**", True),
        ("Vibe/Deep/Deeper Still", "Vibe/**", True),
        ("Vibe", "Vibe/**", False),
        ("Vibe/Golden Hour", "Vibe/*", True),
        ("Vibe/Deep/Deeper Still", "Vibe/*", False),
        ("Bass/Trap", "**", True),
        ("Vibe/Golden Hour", "vibe/**", True),
        ("Bass/Trap", "Vibe/**", False),
        ("Vibe/Golden Hour", "Vibe/Golden?Hour", True),
        ("Bass/Trap", "Bass/T*p", True),
    ],
)
def test_matches(path: str, pattern: str, expected: bool) -> None:
    assert matches(path, pattern) is expected


def test_select_skips_folders_and_smart_playlists() -> None:
    chosen = select(build_tree(ROWS), ["Vibe/**"])
    assert [n.path for n in chosen] == [
        "Vibe/Deep/Deeper Still",
        "Vibe/Golden Hour",
        "Vibe/Late Night",
    ]


def test_select_honours_exclude() -> None:
    chosen = select(build_tree(ROWS), ["Vibe/**"], ["Vibe/Late Night"])
    assert "Vibe/Late Night" not in [n.path for n in chosen]


def test_double_star_is_the_only_way_to_hit_everything() -> None:
    """A global sort must be opted into explicitly."""
    everything = {n.path for n in select(build_tree(ROWS), ["**"])}
    assert everything == {
        "Vibe/Golden Hour",
        "Vibe/Late Night",
        "Vibe/Deep/Deeper Still",
        "Bass/Trap",
    }
    assert select(build_tree(ROWS), ["Vibe/**"]) != select(build_tree(ROWS), ["**"])


def test_no_targets_selects_nothing() -> None:
    assert select(build_tree(ROWS), []) == []
