from __future__ import annotations

import datetime as dt

import pytest

from rekordbox_playlist_sorter.grouping import DatePart, Divisor, Exact, KeyGrouping, Ranges
from rekordbox_playlist_sorter.keys import parse_key


def test_exact_passes_value_through() -> None:
    assert Exact().apply(124.0) == 124.0
    assert Exact().apply(None) is None


@pytest.mark.parametrize(
    ("bpm", "bucket"), [(120.0, 12), (129.9, 12), (130.0, 13), (119.9, 11), (0.0, 0)]
)
def test_divisor_buckets(bpm: float, bucket: int) -> None:
    assert Divisor(10).apply(bpm) == bucket


def test_divisor_groups_neighbours_together() -> None:
    """The whole point: near-identical BPMs must land in one bucket so the
    next sort level gets a say."""
    g = Divisor(10)
    assert g.apply(124.03) == g.apply(128.97)
    assert g.apply(124.03) != g.apply(131.0)


def test_divisor_offset_shifts_boundaries() -> None:
    assert Divisor(10, offset=5).apply(124.0) == 11  # band 115-125
    assert Divisor(10, offset=5).apply(126.0) == 12  # band 125-135


def test_divisor_describe() -> None:
    assert Divisor(10).describe(124.0) == "120-130"
    assert Divisor(10).describe(None) == "-"


def test_divisor_passes_none_through() -> None:
    assert Divisor(10).apply(None) is None


@pytest.mark.parametrize(
    ("precision", "expected"),
    [("year", (2024,)), ("month", (2024, 3)), ("day", (2024, 3, 15))],
)
def test_date_precision(precision: str, expected: tuple[int, ...]) -> None:
    assert DatePart(precision).apply(dt.date(2024, 3, 15)) == expected


def test_date_accepts_datetime() -> None:
    assert DatePart("month").apply(dt.datetime(2024, 3, 15, 9, 30)) == (2024, 3)


def test_date_describe() -> None:
    assert DatePart("month").describe(dt.date(2024, 3, 15)) == "2024-03"
    assert DatePart("day").describe(None) == "-"


@pytest.mark.parametrize(
    ("value", "index"), [(80, 0), (90, 1), (109, 1), (110, 2), (127, 2), (128, 3), (200, 3)]
)
def test_ranges_are_lower_inclusive(value: float, index: int) -> None:
    assert Ranges((90, 110, 128)).apply(value) == index


def test_ranges_describe() -> None:
    g = Ranges((90, 110, 128))
    assert g.describe(80) == "<90"
    assert g.describe(100) == "90-110"
    assert g.describe(200) == ">=128"


def test_key_grouping_by_number_merges_modes() -> None:
    g = KeyGrouping("number")
    assert g.apply(parse_key("8A")) == g.apply(parse_key("8B"))
    assert g.describe(parse_key("8A")) == "8"


def test_key_grouping_by_mode() -> None:
    g = KeyGrouping("mode")
    assert g.apply(parse_key("8A")) == g.apply(parse_key("3A"))
    assert g.apply(parse_key("8A")) != g.apply(parse_key("8B"))
    assert g.describe(parse_key("8B")) == "major"


def test_divisor_offset_matches_documented_example() -> None:
    """size 10 with offset 5 yields [75-85), [85-95), ... -- boundaries are
    lower-inclusive, so 85 starts the next band rather than ending the previous."""
    g = Divisor(10, offset=5)
    assert g.describe(75) == "75-85"
    assert g.describe(84.9) == "75-85"
    assert g.describe(85) == "85-95"
    assert g.apply(75) == g.apply(84.9) != g.apply(85)
    assert g.describe(74.9) == "65-75"


def test_missing_renders_as_a_dash_not_the_word_none() -> None:
    """Every grouping must label a blank consistently, so verbose output cannot
    show "None" and be mistaken for a real value."""
    assert Exact().describe(None) == "-"
    assert Divisor(10).describe(None) == "-"
    assert Ranges((90,)).describe(None) == "-"
    assert DatePart("month").describe(None) == "-"
    assert KeyGrouping("number").describe(None) == "-"
