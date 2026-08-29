from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from typing import Any

from rekordbox_playlist_sorter.config import SortConfig, SortLevel
from rekordbox_playlist_sorter.fields import get_field
from rekordbox_playlist_sorter.grouping import DatePart, Divisor, Exact, Grouping, KeyGrouping
from rekordbox_playlist_sorter.sorter import PlaylistPlan, build_entries, sort_entries
from tests.conftest import make_content, make_song


def _config(levels: list[SortLevel], missing: str = "last") -> SortConfig:
    return SortConfig("t", ["**"], levels, [], missing)


def _level(
    prop: str,
    grouping: Grouping | None = None,
    desc: bool = False,
    key_order: str = "camelot",
) -> SortLevel:
    return SortLevel(get_field(prop), grouping or Exact(), desc, key_order)


def _titles(songs: list[Any], config: SortConfig) -> list[str]:
    return [e.title for e in sort_entries(build_entries(songs, config), config)]


def test_single_level_ascending() -> None:
    songs = [
        make_song(make_content(id="a", title="fast", bpm=140.0), 1),
        make_song(make_content(id="b", title="slow", bpm=90.0), 2),
    ]
    assert _titles(songs, _config([_level("BPM")])) == ["slow", "fast"]


def test_descending_direction() -> None:
    songs = [
        make_song(make_content(id="a", title="slow", bpm=90.0), 1),
        make_song(make_content(id="b", title="fast", bpm=140.0), 2),
    ]
    assert _titles(songs, _config([_level("BPM", desc=True)])) == ["fast", "slow"]


def test_grouping_lets_the_second_level_matter() -> None:
    """Without bucketing, BPM alone decides and Key never applies."""
    songs = [
        make_song(make_content(id="a", title="A", bpm=128.0, key="9A"), 1),
        make_song(make_content(id="b", title="B", bpm=121.0, key="1A"), 2),
        make_song(make_content(id="c", title="C", bpm=124.0, key="5A"), 3),
    ]
    ungrouped = _config([_level("BPM"), _level("Key")])
    assert _titles(songs, ungrouped) == ["B", "C", "A"]  # pure BPM order

    grouped = _config([_level("BPM", Divisor(10)), _level("Key")])
    assert _titles(songs, grouped) == ["B", "C", "A"]  # same bucket -> key order

    # Make the key order differ from the BPM order to prove Key is deciding.
    songs[0].Content.Key.ScaleName = "1A"
    songs[1].Content.Key.ScaleName = "9A"
    assert _titles(songs, grouped) == ["A", "C", "B"]


def test_levels_apply_in_order() -> None:
    songs = [
        make_song(make_content(id="a", title="lo-rated", bpm=124.0, key="5A", rating=1), 1),
        make_song(make_content(id="b", title="hi-rated", bpm=124.0, key="5A", rating=5), 2),
    ]
    config = _config([_level("BPM", Divisor(10)), _level("Key"), _level("Rating", desc=True)])
    assert _titles(songs, config) == ["hi-rated", "lo-rated"]


def test_mixed_directions_are_independent() -> None:
    songs = [
        make_song(make_content(id="a", title="A", bpm=124.0, rating=1), 1),
        make_song(make_content(id="b", title="B", bpm=124.0, rating=5), 2),
        make_song(make_content(id="c", title="C", bpm=134.0, rating=1), 3),
    ]
    config = _config([_level("BPM", Divisor(10)), _level("Rating", desc=True)])
    assert _titles(songs, config) == ["B", "A", "C"]


def test_missing_values_go_last_by_default() -> None:
    songs = [
        make_song(make_content(id="a", title="no-key", bpm=124.0, key=None), 1),
        make_song(make_content(id="b", title="has-key", bpm=124.0, key="5A"), 2),
    ]
    config = _config([_level("BPM", Divisor(10)), _level("Key")])
    assert _titles(songs, config) == ["has-key", "no-key"]


def test_missing_first_is_configurable() -> None:
    songs = [
        make_song(make_content(id="a", title="no-key", bpm=124.0, key=None), 1),
        make_song(make_content(id="b", title="has-key", bpm=124.0, key="5A"), 2),
    ]
    config = _config([_level("BPM", Divisor(10)), _level("Key")], missing="first")
    assert _titles(songs, config) == ["no-key", "has-key"]


def test_missing_stays_put_under_desc() -> None:
    """Reversing a level must not drag blanks to the opposite end."""
    songs = [
        make_song(make_content(id="a", title="none", bpm=None), 1),
        make_song(make_content(id="b", title="slow", bpm=90.0), 2),
        make_song(make_content(id="c", title="fast", bpm=140.0), 3),
    ]
    assert _titles(songs, _config([_level("BPM", desc=True)])) == ["fast", "slow", "none"]


def test_sort_is_stable_on_original_position() -> None:
    songs = [
        make_song(make_content(id="a", title="first", bpm=124.0), 1),
        make_song(make_content(id="b", title="second", bpm=124.0), 2),
        make_song(make_content(id="c", title="third", bpm=124.0), 3),
    ]
    assert _titles(songs, _config([_level("BPM")])) == ["first", "second", "third"]


def test_already_sorted_playlist_is_a_noop() -> None:
    songs = [
        make_song(make_content(id="a", title="A", bpm=90.0), 1),
        make_song(make_content(id="b", title="B", bpm=124.0), 2),
    ]
    config = _config([_level("BPM")])
    plan = PlaylistPlan("p", "1", sort_entries(build_entries(songs, config), config))
    assert plan.moves == []
    assert not plan.changed


def test_text_sort_is_case_insensitive() -> None:
    songs = [
        make_song(make_content(id="a", title="A", artist="zeta"), 1),
        make_song(make_content(id="b", title="B", artist="Alpha"), 2),
    ]
    assert _titles(songs, _config([_level("Artist")])) == ["B", "A"]


def test_date_grouping_then_secondary() -> None:
    songs = [
        make_song(make_content(id="a", title="mar-late", stock_date="2024-03-30", bpm=140.0), 1),
        make_song(make_content(id="b", title="mar-early", stock_date="2024-03-01", bpm=90.0), 2),
        make_song(make_content(id="c", title="feb", stock_date="2024-02-11", bpm=120.0), 3),
    ]
    config = _config([_level("DateAdded", DatePart("month")), _level("BPM")])
    assert _titles(songs, config) == ["feb", "mar-early", "mar-late"]


def test_plan_reports_new_positions() -> None:
    songs = [
        make_song(make_content(id="a", title="fast", bpm=140.0), 1),
        make_song(make_content(id="b", title="slow", bpm=90.0), 2),
    ]
    config = _config([_level("BPM")])
    plan = PlaylistPlan("p", "1", sort_entries(build_entries(songs, config), config))
    assert [(e.title, n) for e, n in plan.moves] == [("slow", 1), ("fast", 2)]


def test_bpm_is_scaled_from_rekordbox_storage() -> None:
    content = make_content(bpm=124.5)
    assert content.BPM == 12450
    assert get_field("BPM").extract(content) == 124.5


def test_zero_bpm_reads_as_missing() -> None:
    assert get_field("BPM").extract(make_content(bpm=0.0)) is None


def test_date_added_uses_stockdate_not_created_at() -> None:
    """created_at is a bulk-import timestamp and must not stand in for DateAdded."""
    content = make_content(stock_date="2018-08-12", created_at=dt.datetime(2020, 5, 2, 16, 29))
    assert get_field("DateAdded").extract(content) == dt.date(2018, 8, 12)
    assert get_field("DateAddedExact").extract(content) == dt.datetime(2020, 5, 2, 16, 29)


def test_mixed_notation_sorts_on_one_scale() -> None:
    """A library holding both notations must interleave, not segregate.

    Notation is a per-track storage detail, so it is normalised away before
    comparison: 'Am' is Camelot 8A and belongs among the 8A tracks, not in a
    separate classical run.
    """
    songs = [
        make_song(make_content(id="a", title="7A", key="7A"), 1),
        make_song(make_content(id="b", title="Am", key="Am"), 2),
        make_song(make_content(id="c", title="8A", key="8A"), 3),
        make_song(make_content(id="d", title="Gm", key="Gm"), 4),
    ]
    config = _config([_level("Key")])
    # Gm==6A, 7A, then Am==8A ties with 8A and holds its original position.
    assert _titles(songs, config) == ["Gm", "7A", "Am", "8A"]


def test_notation_does_not_affect_grouping() -> None:
    """'Am' and '8A' are the same key, so key_number must group them together."""
    songs = [
        make_song(make_content(id="a", title="Am", key="Am"), 1),
        make_song(make_content(id="b", title="8B", key="8B"), 2),
        make_song(make_content(id="c", title="8A", key="8A"), 3),
    ]
    entries = build_entries(songs, _config([_level("Key", KeyGrouping("number"))]))
    assert {e.labels[0] for e in entries} == {"8"}


def test_colour_sorts_in_rekordbox_order_not_alphabetically() -> None:
    """Rekordbox orders colours Pink..Purple via DjmdColor.SortKey.

    Sorting the names as text would give Aqua, Blue, Green, ... instead.
    """
    palette = [(1, "Pink"), (5, "Green"), (8, "Purple"), (2, "Red")]
    songs = [
        make_song(
            make_content(id=f"c{i}", title=name, Color=SimpleNamespace(SortKey=key, Commnt=name)),
            i,
        )
        for i, (key, name) in enumerate(palette, start=1)
    ]
    assert _titles(songs, _config([_level("Color")])) == ["Pink", "Red", "Green", "Purple"]


def test_colour_label_reads_as_its_name() -> None:
    song = make_song(make_content(id="c1", Color=SimpleNamespace(SortKey=5, Commnt="Green")), 1)
    entries = build_entries([song], _config([_level("Color")]))
    assert entries[0].labels == ("Green",)


def test_unrated_tracks_are_missing_not_zero() -> None:
    """Rating 0 means unrated, so it is placed by `missing`, not sorted as lowest."""
    songs = [
        make_song(make_content(id="a", title="unrated", rating=0), 1),
        make_song(make_content(id="b", title="one-star", rating=1), 2),
    ]
    assert _titles(songs, _config([_level("Rating")])) == ["one-star", "unrated"]
    assert _titles(songs, _config([_level("Rating")], missing="first")) == ["unrated", "one-star"]


def test_file_type_maps_codes_to_extensions() -> None:
    assert get_field("FileType").extract(make_content(FileType=1)) == "mp3"
    assert get_field("FileType").extract(make_content(FileType=5)) == "flac"
    assert get_field("FileType").extract(make_content(FileType=11)) == "wav"
    assert get_field("FileType").extract(make_content(FileType=99)) == "type99"
    assert get_field("FileType").extract(make_content(FileType=0)) is None
