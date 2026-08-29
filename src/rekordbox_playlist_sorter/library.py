"""The Rekordbox database layer, and the safety rules around writing to it.

Writing to a live Rekordbox library is the risky part of this tool, so the
guards live here rather than in the CLI: nothing can reach a write without
passing them.
"""

from __future__ import annotations

import csv
import io
import logging
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from pyrekordbox import Rekordbox6Database

from rekordbox_playlist_sorter.config import Config
from rekordbox_playlist_sorter.playlists import PlaylistNode, build_tree, select
from rekordbox_playlist_sorter.sorter import PlaylistPlan, build_entries, sort_entries

log = logging.getLogger("rekordbox_playlist_sorter")

#: Process names that hold a lock on master.db.
REKORDBOX_PROCESSES = ("rekordbox.exe", "rekordboxAgent.exe", "rekordbox")


class _SuppressUnsupportedOS(logging.Filter):
    """Drop pyrekordbox's "OS ... not supported!" warning.

    It fires every time pyrekordbox tries to autodetect a Rekordbox install,
    which it cannot do on Linux -- several times per run, and twice per
    occurrence once our own root handler is attached. We require an explicit
    ``database.path`` there and say so in a clear error if it is missing, so the
    warning only reports a condition already handled.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        return "not supported" not in record.getMessage()


def quieten_pyrekordbox() -> None:
    """Install the filter on pyrekordbox's config logger."""
    logging.getLogger("pyrekordbox.config").addFilter(_SuppressUnsupportedOS())


class LibraryError(Exception):
    """Raised when the library cannot be opened or is unsafe to write to."""


def parse_tasklist(output: str) -> list[str]:
    """Extract Rekordbox process names from ``tasklist.exe /FO CSV /NH`` output.

    Matching is exact against :data:`REKORDBOX_PROCESSES`, so the auto-updater
    ("Upmgr rekordbox.exe") does not count as Rekordbox holding the database --
    and because image names are CSV-quoted, one containing a space stays intact
    rather than being truncated at the space.
    """
    wanted = {name.lower() for name in REKORDBOX_PROCESSES}
    names = []
    for row in csv.reader(io.StringIO(output)):
        if row and row[0].strip().lower() in wanted:
            names.append(row[0].strip())
    return names


def rekordbox_processes() -> list[str]:
    """Return running Rekordbox process names, best-effort.

    Under WSL the app runs on the Windows side, so we ask Windows via
    ``tasklist.exe``; ``psutil`` alone would never see it.
    """
    found: list[str] = []
    try:
        import psutil

        for proc in psutil.process_iter(["name"]):
            name = proc.info.get("name") or ""
            if name.lower() in {p.lower() for p in REKORDBOX_PROCESSES}:
                found.append(name)
    except Exception:
        log.debug("psutil process scan failed", exc_info=True)

    try:
        # CSV output, no header: image names are quoted, so names containing a
        # space ("Upmgr rekordbox.exe", the updater) parse as one field instead
        # of being truncated at the space.
        out = subprocess.run(
            ["tasklist.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        ).stdout
        found.extend(parse_tasklist(out))
    except (OSError, subprocess.SubprocessError, csv.Error):
        log.debug("tasklist.exe unavailable (not WSL/Windows?)")

    return sorted(set(found))


def backup_database(db_path: Path, backup_dir: Path) -> Path:
    """Copy the database aside before writing. Returns the backup path."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = backup_dir / f"{db_path.stem}-{stamp}{db_path.suffix}"
    log.info("Backing up %s -> %s (%.1f MB)", db_path, destination, db_path.stat().st_size / 1e6)
    shutil.copy2(db_path, destination)
    return destination


def open_database(config: Config) -> Rekordbox6Database:
    """Open the Rekordbox database named by *config*.

    A path is effectively mandatory on Linux/WSL: pyrekordbox's autodetection
    only knows Windows and macOS install locations.
    """
    path = config.database.path
    if path is None:
        log.warning("No database.path set -- falling back to autodetection (fails under WSL).")
        try:
            return Rekordbox6Database(key=config.database.key or "")
        except Exception as exc:
            raise LibraryError(
                f"could not autodetect the Rekordbox database ({exc}). "
                "Set database.path in your config -- required on Linux/WSL."
            ) from exc

    if not path.is_file():
        raise LibraryError(f"database not found: {path}")
    try:
        return Rekordbox6Database(path, key=config.database.key or "")
    except Exception as exc:
        raise LibraryError(f"could not open {path}: {exc}") from exc


def plan_sorts(db: Rekordbox6Database, config: Config) -> list[tuple[str, list[PlaylistPlan]]]:
    """Compute the new ordering for every enabled sort. Reads only."""
    nodes: list[PlaylistNode] = build_tree(db.get_playlist().all())
    results: list[tuple[str, list[PlaylistPlan]]] = []

    for sort in config.sorts:
        if not sort.enabled:
            log.info("Skipping disabled sort %r", sort.name)
            continue
        chosen = select(nodes, sort.targets, sort.exclude)
        if not chosen:
            log.warning(
                "Sort %r matched no sortable playlists (targets: %s)", sort.name, sort.targets
            )
        plans: list[PlaylistPlan] = []
        for node in chosen:
            songs = db.get_playlist_songs(PlaylistID=node.id).all()
            if len(songs) < 2:
                continue
            entries = build_entries(songs, sort)
            plans.append(PlaylistPlan(node.path, node.id, sort_entries(entries, sort)))
        results.append((sort.name, plans))
    return results


def apply_plan(db: Rekordbox6Database, plan: PlaylistPlan) -> int:
    """Write a playlist's new order. Returns the number of tracks moved.

    Uses ``move_song_in_playlist`` rather than assigning ``TrackNo`` directly so
    that Rekordbox's USN bookkeeping stays consistent -- getting that wrong is
    what makes a library look corrupted to the app.
    """
    moved = 0
    # Apply in target order: each move settles one position, so earlier moves
    # are never disturbed by later ones.
    for index, entry in enumerate(plan.ordered, start=1):
        current = entry.song.TrackNo
        if current != index:
            db.move_song_in_playlist(plan.playlist_id, entry.song, index)
            moved += 1
    return moved
