from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from rekordbox_playlist_sorter.config import ConfigError, load, parse
from rekordbox_playlist_sorter.grouping import DatePart, Divisor, Exact, KeyGrouping, Ranges

MINIMAL = {
    "database": {"path": "/tmp/master.db"},
    "sorts": [{"name": "s", "targets": ["Vibe/**"], "sort_by": [{"property": "BPM"}]}],
}


def test_minimal_config_parses() -> None:
    config = parse(MINIMAL)
    assert config.database.path == Path("/tmp/master.db")
    assert config.sorts[0].targets == ["Vibe/**"]
    assert config.sorts[0].levels[0].field.name == "BPM"


def test_dry_run_defaults_to_true() -> None:
    """The safe default must survive: an omitted option cannot mean 'write'."""
    config = parse(MINIMAL)
    assert config.options.dry_run is True
    assert config.options.backup is True
    assert config.options.require_rekordbox_closed is True


def test_defaults_on_a_level() -> None:
    level = parse(MINIMAL).sorts[0].levels[0]
    assert isinstance(level.grouping, Exact)
    assert level.descending is False
    assert parse(MINIMAL).sorts[0].missing == "last"


def test_targets_are_mandatory() -> None:
    """There must be no implicit global sort."""
    data = {"sorts": [{"name": "s", "sort_by": [{"property": "BPM"}]}]}
    with pytest.raises(ConfigError, match="targets"):
        parse(data)


def test_single_target_string_is_accepted() -> None:
    data = {"sorts": [{"targets": "Vibe/**", "sort_by": [{"property": "BPM"}]}]}
    assert parse(data).sorts[0].targets == ["Vibe/**"]


def test_unknown_property_is_rejected() -> None:
    data = {"sorts": [{"targets": ["**"], "sort_by": [{"property": "Loudness"}]}]}
    with pytest.raises(ConfigError, match="unknown property"):
        parse(data)


def test_unknown_property_error_lists_the_valid_ones() -> None:
    data = {"sorts": [{"targets": ["**"], "sort_by": [{"property": "Loudness"}]}]}
    with pytest.raises(ConfigError, match="BPM") as excinfo:
        parse(data)
    assert "DateAdded" in str(excinfo.value)


def test_unknown_option_is_rejected() -> None:
    """A typo should stop the run rather than be silently ignored."""
    data = {"sorts": [{"targets": ["**"], "sort_by": [{"property": "BPM"}], "grouping": "x"}]}
    with pytest.raises(ConfigError, match="unknown option"):
        parse(data)


def test_grouping_types_parse() -> None:
    def group(prop: str, spec: object) -> object:
        data = {"sorts": [{"targets": ["**"], "sort_by": [{"property": prop, "group": spec}]}]}
        return parse(data).sorts[0].levels[0].grouping

    assert group("BPM", {"type": "divisor", "size": 10}) == Divisor(10.0, 0.0)
    assert group("BPM", {"type": "divisor", "size": 10, "offset": 5}) == Divisor(10.0, 5.0)
    assert group("BPM", {"type": "ranges", "bounds": [90, 128]}) == Ranges((90.0, 128.0))
    assert group("DateAdded", {"type": "month"}) == DatePart("month")
    assert group("DateAdded", "year") == DatePart("year")
    assert group("Key", {"type": "key_number"}) == KeyGrouping("number")


def test_divisor_rejects_non_numeric_property() -> None:
    data = {
        "sorts": [
            {
                "targets": ["**"],
                "sort_by": [{"property": "Title", "group": {"type": "divisor", "size": 10}}],
            }
        ]
    }
    with pytest.raises(ConfigError, match="numeric property"):
        parse(data)


def test_date_grouping_rejects_non_date_property() -> None:
    data = {
        "sorts": [{"targets": ["**"], "sort_by": [{"property": "BPM", "group": {"type": "month"}}]}]
    }
    with pytest.raises(ConfigError, match="date property"):
        parse(data)


@pytest.mark.parametrize("size", [0, -5, "ten", None])
def test_divisor_size_must_be_positive(size: object) -> None:
    data = {
        "sorts": [
            {
                "targets": ["**"],
                "sort_by": [{"property": "BPM", "group": {"type": "divisor", "size": size}}],
            }
        ]
    }
    with pytest.raises(ConfigError, match="positive number"):
        parse(data)


def test_ranges_bounds_must_ascend() -> None:
    data = {
        "sorts": [
            {
                "targets": ["**"],
                "sort_by": [{"property": "BPM", "group": {"type": "ranges", "bounds": [128, 90]}}],
            }
        ]
    }
    with pytest.raises(ConfigError, match="ascending"):
        parse(data)


def test_key_order_only_on_key_property() -> None:
    data = {
        "sorts": [{"targets": ["**"], "sort_by": [{"property": "BPM", "key_order": "camelot"}]}]
    }
    with pytest.raises(ConfigError, match="only valid on the Key property"):
        parse(data)


@pytest.mark.parametrize(
    ("field", "value", "match"),
    [("direction", "sideways", "direction"), ("missing", "middle", "missing")],
)
def test_enum_validation(field: str, value: str, match: str) -> None:
    sort: dict[str, Any] = {"targets": ["**"], "sort_by": [{"property": "BPM"}]}
    if field == "direction":
        sort["sort_by"][0]["direction"] = value
    else:
        sort[field] = value
    with pytest.raises(ConfigError, match=match):
        parse({"sorts": [sort]})


def test_empty_sort_by_is_rejected() -> None:
    with pytest.raises(ConfigError, match="sort_by"):
        parse({"sorts": [{"targets": ["**"], "sort_by": []}]})


def test_sorts_are_required() -> None:
    with pytest.raises(ConfigError, match="sorts"):
        parse({"database": {"path": "/tmp/x.db"}})


def test_load_reports_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load(tmp_path / "nope.yaml")


def test_load_reports_bad_yaml(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("sorts: [\n  unclosed")
    with pytest.raises(ConfigError, match="invalid YAML"):
        load(path)


def test_load_reports_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "empty.yaml"
    path.write_text("")
    with pytest.raises(ConfigError, match="empty"):
        load(path)


def test_shipped_example_config_is_valid() -> None:
    """The example must never drift out of sync with the validator."""
    config = parse(yaml.safe_load(Path("config.yaml.example").read_text()))
    assert config.options.dry_run is True
    assert len(config.sorts) == 3
    assert config.sorts[0].enabled is True
    assert [s.enabled for s in config.sorts[1:]] == [False, False]


@pytest.mark.skipif(
    not Path("config.yaml").exists(),
    reason="config.yaml is gitignored: it holds a local database path and is absent in CI",
)
def test_shipped_working_config_is_valid() -> None:
    config = parse(yaml.safe_load(Path("config.yaml").read_text()))
    assert config.database.path is not None
    assert config.options.dry_run is True


def test_property_names_ignore_case_and_separators() -> None:
    for spelling in ("DateAdded", "Date Added", "date_added", "date-added", "DATEADDED"):
        data = {"sorts": [{"targets": ["**"], "sort_by": [{"property": spelling}]}]}
        assert parse(data).sorts[0].levels[0].field.name == "DateAdded"


def test_aliases_resolve_to_canonical_properties() -> None:
    for alias, canonical in [
        ("Tempo", "BPM"),
        ("Colour", "Color"),
        ("Duration", "Time"),
        ("TrackNo", "TrackNumber"),
        ("Format", "FileType"),
        ("Stars", "Rating"),
        ("Location", "FilePath"),
    ]:
        data = {"sorts": [{"targets": ["**"], "sort_by": [{"property": alias}]}]}
        assert parse(data).sorts[0].levels[0].field.name == canonical


def test_date_grouping_works_through_an_alias() -> None:
    """Aliases must carry the canonical property's type through validation."""
    data = {
        "sorts": [
            {"targets": ["**"], "sort_by": [{"property": "Added", "group": {"type": "month"}}]}
        ]
    }
    assert parse(data).sorts[0].levels[0].field.name == "DateAdded"


def test_alias_of_a_text_property_still_rejects_divisor() -> None:
    data = {
        "sorts": [
            {
                "targets": ["**"],
                "sort_by": [{"property": "Name", "group": {"type": "divisor", "size": 2}}],
            }
        ]
    }
    with pytest.raises(ConfigError, match="numeric property"):
        parse(data)
