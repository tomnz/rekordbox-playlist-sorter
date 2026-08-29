from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from rekordbox_playlist_sorter.config import Config, DatabaseConfig, Options, SortConfig, SortLevel
from rekordbox_playlist_sorter.fields import get_field
from rekordbox_playlist_sorter.grouping import Divisor, Exact
from rekordbox_playlist_sorter.library import (
    LibraryError,
    apply_plan,
    backup_database,
    open_database,
    parse_tasklist,
    plan_sorts,
    quieten_pyrekordbox,
)
from rekordbox_playlist_sorter.sorter import PlaylistPlan, build_entries, sort_entries
from tests.conftest import FakeDatabase, make_content, make_playlist_row, make_song

ROWS = [
    make_playlist_row("f", "Vibe", attribute=1),
    make_playlist_row("p1", "Golden Hour", parent="f"),
    make_playlist_row("p2", "Late Night", parent="f"),
    make_playlist_row("p3", "Smart", parent="f", attribute=4),
]


def _songs(*bpms: float) -> list[Any]:
    return [
        make_song(make_content(id=f"c{i}", title=f"t{i}", bpm=bpm), i)
        for i, bpm in enumerate(bpms, start=1)
    ]


def _config(targets: list[str], exclude: list[str] | None = None) -> Config:
    level = SortLevel(get_field("BPM"), Exact(), False, "camelot")
    return Config(
        DatabaseConfig(Path("/tmp/x.db")),
        Options(),
        [SortConfig("s", targets, [level], exclude or [])],
    )


def test_plan_sorts_only_targets_matching_playlists() -> None:
    db = FakeDatabase(ROWS, {"p1": _songs(140, 90), "p2": _songs(140, 90)})
    plans = plan_sorts(db, _config(["Vibe/Golden Hour"]))
    assert [p.path for p in plans[0][1]] == ["Vibe/Golden Hour"]


def test_plan_sorts_skips_smart_playlists() -> None:
    db = FakeDatabase(ROWS, {"p1": _songs(140, 90), "p2": _songs(1, 2), "p3": _songs(140, 90)})
    plans = plan_sorts(db, _config(["Vibe/**"]))
    assert "Vibe/Smart" not in [p.path for p in plans[0][1]]


def test_plan_sorts_skips_single_track_playlists() -> None:
    db = FakeDatabase(ROWS, {"p1": _songs(120), "p2": _songs(140, 90)})
    assert [p.path for p in plan_sorts(db, _config(["Vibe/**"]))[0][1]] == ["Vibe/Late Night"]


def test_plan_sorts_writes_nothing() -> None:
    """Planning must be strictly read-only."""
    db = FakeDatabase(ROWS, {"p1": _songs(140, 90)})
    plan_sorts(db, _config(["Vibe/**"]))
    assert db.moves == [] and not db.committed


def test_disabled_sorts_are_skipped() -> None:
    config = _config(["Vibe/**"])
    disabled = Config(
        config.database,
        config.options,
        [
            SortConfig(s.name, s.targets, s.levels, s.exclude, s.missing, enabled=False)
            for s in config.sorts
        ],
    )
    db = FakeDatabase(ROWS, {"p1": _songs(140, 90)})
    assert plan_sorts(db, disabled) == []


def test_apply_plan_produces_a_clean_permutation() -> None:
    songs = _songs(140, 90, 120)
    level = SortLevel(get_field("BPM"), Exact(), False, "camelot")
    config = SortConfig("s", ["**"], [level])
    plan = PlaylistPlan("p", "p1", sort_entries(build_entries(songs, config), config))
    db = FakeDatabase(ROWS, {"p1": songs})

    apply_plan(db, plan)

    assert sorted(s.TrackNo for s in songs) == [1, 2, 3]
    assert [s.Content.Title for s in sorted(songs, key=lambda s: s.TrackNo)] == ["t2", "t3", "t1"]


def test_apply_plan_is_idempotent() -> None:
    songs = _songs(140, 90, 120)
    level = SortLevel(get_field("BPM"), Divisor(10), False, "camelot")
    config = SortConfig("s", ["**"], [level])
    db = FakeDatabase(ROWS, {"p1": songs})

    plan = PlaylistPlan("p", "p1", sort_entries(build_entries(songs, config), config))
    apply_plan(db, plan)
    again = PlaylistPlan("p", "p1", sort_entries(build_entries(songs, config), config))

    assert again.moves == []
    assert apply_plan(db, again) == 0


def test_open_database_reports_a_missing_file(tmp_path: Path) -> None:
    config = Config(DatabaseConfig(tmp_path / "nope.db"), Options(), [])
    with pytest.raises(LibraryError, match="database not found"):
        open_database(config)


def test_backup_copies_the_file(tmp_path: Path) -> None:
    source = tmp_path / "master.db"
    source.write_bytes(b"payload")
    destination = backup_database(source, tmp_path / "backups")
    assert destination.exists()
    assert destination.read_bytes() == b"payload"
    assert destination.parent.name == "backups"
    assert source.exists(), "the original must not be moved"


TASKLIST_RUNNING = (
    '"Upmgr rekordbox.exe","15684","Console","1","41,680 K"\n'
    '"rekordbox.exe","46480","Console","1","1,381,092 K"\n'
    '"explorer.exe","1234","Console","1","90,000 K"\n'
)
TASKLIST_CLOSED = (
    '"Upmgr rekordbox.exe","15684","Console","1","41,680 K"\n'
    '"explorer.exe","1234","Console","1","90,000 K"\n'
)


def test_tasklist_detects_running_rekordbox() -> None:
    assert parse_tasklist(TASKLIST_RUNNING) == ["rekordbox.exe"]


def test_tasklist_ignores_the_updater() -> None:
    """'Upmgr rekordbox.exe' is the auto-updater and holds no database lock.

    It also contains a space, so a whitespace-splitting parser would read it as
    'Upmgr' -- the CSV format keeps the image name in one field.
    """
    assert parse_tasklist(TASKLIST_CLOSED) == []


def test_tasklist_handles_empty_output() -> None:
    assert parse_tasklist("") == []


def test_unsupported_os_warning_is_suppressed(caplog: pytest.LogCaptureFixture) -> None:
    """pyrekordbox warns that it cannot autodetect on Linux, several times per
    run. We require an explicit database.path there, so the warning is noise."""
    quieten_pyrekordbox()
    logger = logging.getLogger("pyrekordbox.config")
    with caplog.at_level(logging.WARNING):
        logger.warning("OS linux not supported!")
        logger.warning("something else worth hearing")
    assert "not supported" not in caplog.text
    assert "something else worth hearing" in caplog.text
