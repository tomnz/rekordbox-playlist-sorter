from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from rekordbox_playlist_sorter import cli
from tests.conftest import FakeDatabase, make_content, make_playlist_row, make_song

ROWS = [
    make_playlist_row("f", "Vibe", attribute=1),
    make_playlist_row("p1", "Golden Hour", parent="f"),
]

CONFIG = """
database:
  path: "{db}"
options:
  dry_run: {dry_run}
  backup: false
sorts:
  - name: "test"
    targets: ["Vibe/**"]
    sort_by:
      - property: BPM
"""


@pytest.fixture
def unsorted_db() -> FakeDatabase:
    songs = [
        make_song(make_content(id="c1", title="fast", bpm=140.0), 1),
        make_song(make_content(id="c2", title="slow", bpm=90.0), 2),
    ]
    return FakeDatabase(ROWS, {"p1": songs})


@pytest.fixture
def config_file(tmp_path: Path) -> Any:
    def build(dry_run: bool = True) -> Path:
        db = tmp_path / "master.db"
        db.write_bytes(b"x")
        path = tmp_path / "config.yaml"
        path.write_text(CONFIG.format(db=db, dry_run=str(dry_run).lower()))
        return path

    return build


@pytest.fixture(autouse=True)
def _no_real_database(monkeypatch: pytest.MonkeyPatch, unsorted_db: FakeDatabase) -> None:
    monkeypatch.setattr(cli, "open_database", lambda config: unsorted_db)
    monkeypatch.setattr(cli, "rekordbox_processes", lambda: [])


def test_dry_run_is_the_default(config_file: Any, unsorted_db: FakeDatabase, capsys: Any) -> None:
    """The most important guarantee: a bare run writes nothing."""
    assert cli.main(["-c", str(config_file())]) == 0
    assert unsorted_db.moves == []
    assert not unsorted_db.committed
    assert "Nothing was written" in capsys.readouterr().out


def test_apply_writes(config_file: Any, unsorted_db: FakeDatabase, capsys: Any) -> None:
    assert cli.main(["-c", str(config_file()), "--apply"]) == 0
    assert unsorted_db.moves
    assert unsorted_db.committed
    assert "Applied" in capsys.readouterr().out


def test_dry_run_flag_overrides_a_writing_config(
    config_file: Any, unsorted_db: FakeDatabase
) -> None:
    assert cli.main(["-c", str(config_file(dry_run=False)), "--dry-run"]) == 0
    assert not unsorted_db.committed


def test_config_dry_run_false_writes_without_the_flag(
    config_file: Any, unsorted_db: FakeDatabase
) -> None:
    assert cli.main(["-c", str(config_file(dry_run=False))]) == 0
    assert unsorted_db.committed


def test_refuses_to_write_while_rekordbox_runs(
    config_file: Any, unsorted_db: FakeDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "rekordbox_processes", lambda: ["rekordbox.exe"])
    assert cli.main(["-c", str(config_file()), "--apply"]) == 3
    assert unsorted_db.moves == []
    assert not unsorted_db.committed


def test_force_overrides_the_running_check(
    config_file: Any, unsorted_db: FakeDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "rekordbox_processes", lambda: ["rekordbox.exe"])
    assert cli.main(["-c", str(config_file()), "--apply", "--force"]) == 0
    assert unsorted_db.committed


def test_running_rekordbox_does_not_block_a_dry_run(
    config_file: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "rekordbox_processes", lambda: ["rekordbox.exe"])
    assert cli.main(["-c", str(config_file())]) == 0


def test_backup_runs_before_writing(
    config_file: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unsorted_db: FakeDatabase
) -> None:
    calls: list[tuple[Path, Path]] = []

    def fake_backup(db: Path, out: Path) -> Path:
        calls.append((db, out))
        return out / "b.db"

    monkeypatch.setattr(cli, "backup_database", fake_backup)
    path = tmp_path / "config.yaml"
    db = tmp_path / "master.db"
    db.write_bytes(b"x")
    path.write_text(CONFIG.format(db=db, dry_run="true").replace("backup: false", "backup: true"))
    assert cli.main(["-c", str(path), "--apply"]) == 0
    assert len(calls) == 1
    assert unsorted_db.committed


def test_no_backup_flag_skips_it(
    config_file: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = []
    monkeypatch.setattr(cli, "backup_database", lambda db, out: called.append(1))
    path = tmp_path / "config.yaml"
    db = tmp_path / "master.db"
    db.write_bytes(b"x")
    path.write_text(CONFIG.format(db=db, dry_run="true").replace("backup: false", "backup: true"))
    assert cli.main(["-c", str(path), "--apply", "--no-backup"]) == 0
    assert called == []


def test_already_sorted_library_reports_nothing_to_do(
    config_file: Any, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    songs = [
        make_song(make_content(id="c1", title="slow", bpm=90.0), 1),
        make_song(make_content(id="c2", title="fast", bpm=140.0), 2),
    ]
    sorted_db = FakeDatabase(ROWS, {"p1": songs})
    monkeypatch.setattr(cli, "open_database", lambda config: sorted_db)
    assert cli.main(["-c", str(config_file()), "--apply"]) == 0
    assert not sorted_db.committed
    assert "Nothing to do" in capsys.readouterr().out


def test_bad_config_exits_two(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("sorts:\n  - targets: ['**']\n    sort_by: [{property: Nope}]\n")
    assert cli.main(["-c", str(path)]) == 2
    assert "unknown property" in caplog.text


def test_missing_config_exits_two(tmp_path: Path) -> None:
    assert cli.main(["-c", str(tmp_path / "absent.yaml")]) == 2


def test_database_is_closed_even_on_success(config_file: Any, unsorted_db: FakeDatabase) -> None:
    cli.main(["-c", str(config_file())])
    assert unsorted_db.closed


def test_list_playlists(config_file: Any, capsys: Any) -> None:
    assert cli.main(["-c", str(config_file()), "--list-playlists"]) == 0
    out = capsys.readouterr().out
    assert "folder    Vibe" in out
    assert "playlist  Vibe/Golden Hour" in out


def test_list_properties_needs_no_database(capsys: Any) -> None:
    assert cli.main(["--list-properties"]) == 0
    out = capsys.readouterr().out
    assert "BPM" in out and "DateAdded" in out


def test_version() -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--version"])
    assert excinfo.value.code == 0


def test_verbose_shows_group_labels(config_file: Any, capsys: Any) -> None:
    assert cli.main(["-c", str(config_file()), "-v"]) == 0
    assert "(was 1)" in capsys.readouterr().out


def test_db_flag_overrides_config_path(
    config_file: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []

    def capture(config: Any) -> FakeDatabase:
        seen.append(config.database.path)
        return FakeDatabase(ROWS, {"p1": []})

    monkeypatch.setattr(cli, "open_database", capture)
    override = tmp_path / "other.db"
    cli.main(["-c", str(config_file()), "--db", str(override)])
    assert seen == [override]
