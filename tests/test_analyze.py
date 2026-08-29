from __future__ import annotations

from typing import Any

from rekordbox_playlist_sorter.analyze import analyse_sort, format_analysis
from rekordbox_playlist_sorter.config import SortConfig, SortLevel
from rekordbox_playlist_sorter.fields import get_field
from rekordbox_playlist_sorter.grouping import Divisor, Exact
from rekordbox_playlist_sorter.playlists import build_tree
from tests.conftest import FakeDatabase, make_content, make_playlist_row, make_song

ROWS = [
    make_playlist_row("f", "Vibe", attribute=1),
    make_playlist_row("p1", "Golden Hour", parent="f"),
]


def _level(prop: str, grouping: Any = None) -> SortLevel:
    return SortLevel(get_field(prop), grouping or Exact(), False, "camelot")


def _nodes() -> Any:
    return build_tree(ROWS)


def test_top_level_takes_every_pair_when_values_are_unique() -> None:
    """A level above a unique property never gets to run."""
    songs = [
        make_song(make_content(id=f"c{i}", title=f"t{i}", bpm=100.0 + i, key="5A"), i)
        for i in range(1, 5)
    ]
    sort = SortConfig("s", ["Vibe/**"], [_level("BPM"), _level("Key")])
    a = analyse_sort(FakeDatabase(ROWS, {"p1": songs}), sort, _nodes())
    assert a.pairs == 3
    assert a.levels[0].decided == 3
    assert a.levels[1].decided == 0
    assert a.undecided == 0


def test_grouping_hands_decisions_to_the_next_level() -> None:
    """Bucketing the top level is what lets a lower one participate."""
    songs = [
        make_song(make_content(id="a", title="a", bpm=121.0, key="9A"), 1),
        make_song(make_content(id="b", title="b", bpm=124.0, key="1A"), 2),
        make_song(make_content(id="c", title="c", bpm=127.0, key="5A"), 3),
    ]
    nodes, db = _nodes(), FakeDatabase(ROWS, {"p1": songs})

    ungrouped = analyse_sort(
        db, SortConfig("s", ["Vibe/**"], [_level("BPM"), _level("Key")]), nodes
    )
    assert ungrouped.levels[1].decided == 0

    grouped = analyse_sort(
        db, SortConfig("s", ["Vibe/**"], [_level("BPM", Divisor(10)), _level("Key")]), nodes
    )
    assert grouped.levels[0].decided == 0
    assert grouped.levels[1].decided == 2


def test_undecided_pairs_are_counted() -> None:
    songs = [
        make_song(make_content(id="a", title="a", bpm=124.0), 1),
        make_song(make_content(id="b", title="b", bpm=124.0), 2),
    ]
    a = analyse_sort(
        FakeDatabase(ROWS, {"p1": songs}), SortConfig("s", ["**"], [_level("BPM")]), _nodes()
    )
    assert a.undecided == 1
    assert a.levels[0].decided == 0


def test_blank_values_are_counted_per_level() -> None:
    songs = [
        make_song(make_content(id="a", title="a", bpm=124.0, rating=0), 1),
        make_song(make_content(id="b", title="b", bpm=130.0, rating=4), 2),
    ]
    sort = SortConfig("s", ["**"], [_level("BPM"), _level("Rating")])
    a = analyse_sort(FakeDatabase(ROWS, {"p1": songs}), sort, _nodes())
    assert a.levels[0].blank == 0
    assert a.levels[1].blank == 1


def test_group_sizes_are_reported() -> None:
    songs = [
        make_song(make_content(id="a", title="a", bpm=121.0), 1),
        make_song(make_content(id="b", title="b", bpm=124.0), 2),
        make_song(make_content(id="c", title="c", bpm=134.0), 3),
    ]
    sort = SortConfig("s", ["**"], [_level("BPM", Divisor(10))])
    a = analyse_sort(FakeDatabase(ROWS, {"p1": songs}), sort, _nodes())
    assert a.levels[0].groups == {"120-130": 2, "130-140": 1}


def test_analysis_writes_nothing() -> None:
    songs = [
        make_song(make_content(id="a", title="a", bpm=140.0), 1),
        make_song(make_content(id="b", title="b", bpm=90.0), 2),
    ]
    db = FakeDatabase(ROWS, {"p1": songs})
    analyse_sort(db, SortConfig("s", ["**"], [_level("BPM")]), _nodes())
    assert db.moves == []
    assert not db.committed


def test_unmatched_targets_are_reported() -> None:
    a = analyse_sort(
        FakeDatabase(ROWS, {}), SortConfig("s", ["Nope/**"], [_level("BPM")]), _nodes()
    )
    assert a.empty_targets
    assert "no playlists matched" in format_analysis(a)


def test_format_includes_the_headline_numbers() -> None:
    songs = [
        make_song(make_content(id="a", title="a", bpm=140.0), 1),
        make_song(make_content(id="b", title="b", bpm=90.0), 2),
    ]
    sort = SortConfig("my sort", ["**"], [_level("BPM")])
    text = format_analysis(analyse_sort(FakeDatabase(ROWS, {"p1": songs}), sort, _nodes()))
    assert "my sort" in text
    assert "1 playlists, 2 tracks, 1 adjacent pairs" in text
    assert "BPM" in text
