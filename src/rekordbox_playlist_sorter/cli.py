"""Command line entry point for rekordbox_playlist_sorter."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy.exc import DatabaseError

from rekordbox_playlist_sorter import __version__
from rekordbox_playlist_sorter.analyze import analyse, format_analysis
from rekordbox_playlist_sorter.config import Config, ConfigError, load
from rekordbox_playlist_sorter.fields import all_fields
from rekordbox_playlist_sorter.library import (
    DatabaseUnavailableError,
    LibraryError,
    apply_plan,
    backup_database,
    describe_unavailable,
    open_database,
    plan_sorts,
    quieten_pyrekordbox,
    rekordbox_processes,
)
from rekordbox_playlist_sorter.playlists import build_tree
from rekordbox_playlist_sorter.sorter import PlaylistPlan

log = logging.getLogger("rekordbox_playlist_sorter")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rekordbox-playlist-sorter",
        description="Sort Rekordbox playlists according to a YAML configuration.",
        epilog="By default nothing is written: pass --apply to commit changes.",
    )
    parser.add_argument(
        "-c",
        "--config",
        type=Path,
        default=Path("config.yaml"),
        help="path to the config file (default: config.yaml)",
    )
    parser.add_argument(
        "--db", type=Path, default=None, help="override database.path from the config"
    )
    parser.add_argument(
        "--apply", action="store_true", help="actually write the new order to the database"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="force a preview even if the config enables writing"
    )
    parser.add_argument(
        "--no-backup", action="store_true", help="skip the pre-write backup (not recommended)"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="write even if Rekordbox appears to be running (dangerous)",
    )
    parser.add_argument(
        "--analyze",
        "--analyse",
        dest="analyze",
        action="store_true",
        help="report which sort levels actually decide the order, and exit",
    )
    parser.add_argument(
        "--list-playlists", action="store_true", help="print every playlist path and exit"
    )
    parser.add_argument(
        "--list-properties", action="store_true", help="print the sortable properties and exit"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="show per-track detail")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _print_plan(plan: PlaylistPlan, verbose: bool) -> None:
    moves = plan.moves
    marker = "~" if moves else " "
    print(f"  {marker} {plan.path}  ({len(plan.ordered)} tracks, {len(moves)} moved)")
    if not verbose or not moves:
        return
    for index, entry in enumerate(plan.ordered, start=1):
        shift = "" if entry.original_track_no == index else f"  (was {entry.original_track_no})"
        groups = " | ".join(entry.labels)
        print(f"      {index:>4}. [{groups}] {entry.title}{shift}")


def _resolve_write_mode(args: argparse.Namespace, config: Config) -> bool:
    """Decide whether this run writes. Explicit flags beat the config file."""
    if args.dry_run:
        return False
    if args.apply:
        return True
    return not config.options.dry_run


def run(args: argparse.Namespace) -> int:
    try:
        config = load(args.config)
    except ConfigError as exc:
        log.error("Config error: %s", exc)
        return 2

    if args.db is not None:
        config = Config(
            type(config.database)(args.db.expanduser(), config.database.key),
            config.options,
            config.sorts,
        )

    # Reading while Rekordbox is open is not always fatal -- natively it may
    # succeed but return a half-written picture, and Rekordbox would overwrite
    # anything we changed when it exits. Warn on every run; only writes refuse.
    if running := rekordbox_processes():
        log.warning(
            "Rekordbox is running (%s). Close it before applying changes; "
            "results read while it is open may be out of date.",
            ", ".join(running),
        )

    try:
        db = open_database(config)
    except DatabaseUnavailableError as exc:
        log.error("%s", exc)
        return 3
    except LibraryError as exc:
        log.error("%s", exc)
        return 2

    try:
        if args.list_playlists:
            for node in sorted(build_tree(db.get_playlist().all()), key=lambda n: n.path.lower()):
                kind = "folder" if node.is_folder else ("smart" if node.is_smart else "playlist")
                print(f"  {kind:<9} {node.path}")
            return 0

        if args.analyze:
            for analysis in analyse(db, config, build_tree(db.get_playlist().all())):
                print(format_analysis(analysis))
            return 0

        writing = _resolve_write_mode(args, config)

        if writing and config.options.require_rekordbox_closed and not args.force and running:
            log.error(
                "Rekordbox is running (%s). Close it before writing, or pass --force "
                "to override. Rekordbox caches playlists in memory and will overwrite "
                "these changes when it exits.",
                ", ".join(running),
            )
            return 3

        plans = plan_sorts(db, config)

        total_moves = 0
        for name, playlist_plans in plans:
            changed = [p for p in playlist_plans if p.changed]
            print(f"\n{name}: {len(playlist_plans)} playlist(s), {len(changed)} needing changes")
            for plan in playlist_plans:
                _print_plan(plan, args.verbose)
            total_moves += sum(len(p.moves) for p in changed)

        if total_moves == 0:
            print("\nNothing to do -- every targeted playlist is already in order.")
            return 0

        if not writing:
            print(f"\nDry run: {total_moves} track move(s) would be made. Nothing was written.")
            print("Re-run with --apply to commit (close Rekordbox first).")
            return 0

        if config.options.backup and not args.no_backup:
            if config.database.path is None:
                log.error("Cannot back up without database.path set. Refusing to write.")
                return 2
            backup_database(config.database.path, config.options.backup_dir)

        applied = 0
        for _, playlist_plans in plans:
            for plan in playlist_plans:
                if plan.changed:
                    applied += apply_plan(db, plan)
        db.commit()
        print(f"\nApplied {applied} track move(s).")
        return 0
    except DatabaseError as exc:
        # Rekordbox can be launched after we opened the file, so the lock can
        # appear part-way through. Nothing is committed on this path.
        log.error("%s", describe_unavailable(config.database.path, exc))
        return 3
    finally:
        db.close()


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )
    quieten_pyrekordbox()

    if args.list_properties:
        fields = all_fields()
        width = max(len(f.name) for f in fields)
        print(f"  {'PROPERTY':<{width}}  {'TYPE':<7}  DESCRIPTION")
        for field in fields:
            print(f"  {field.name:<{width}}  {field.kind:<7}  {field.description}")
            if field.aliases:
                print(f"  {'':<{width}}  {'':<7}  also accepted: {', '.join(field.aliases)}")
        print("\n  Names ignore case, spaces, underscores and hyphens:")
        print('  "Date Added", "date_added" and "dateadded" are the same property.')
        return 0

    try:
        return run(args)
    except KeyboardInterrupt:
        log.error("Interrupted -- no changes were committed.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
