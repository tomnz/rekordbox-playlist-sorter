"""Read-only diagnostics for a sorting configuration.

Tuning a multi-level sort is guesswork without knowing which levels actually
bite. A level below a near-unique one never runs; a level whose property is
mostly blank does less than it appears to. This reports both, plus the group
sizes a level's ``group`` setting produces, so bounds can be chosen from the
real distribution rather than from intuition.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from rekordbox_playlist_sorter.config import Config, SortConfig
from rekordbox_playlist_sorter.playlists import PlaylistNode, select
from rekordbox_playlist_sorter.sorter import build_entries, sort_entries

#: Cap on how many group labels are listed for one level.
MAX_GROUPS_SHOWN = 14


@dataclass
class LevelStats:
    """How one sort level performed across the playlists it ran on."""

    name: str
    grouping: str
    decided: int = 0
    blank: int = 0
    groups: Counter[str] = field(default_factory=Counter)


@dataclass
class SortAnalysis:
    """Aggregate behaviour of one sorting configuration."""

    name: str
    playlists: int = 0
    tracks: int = 0
    pairs: int = 0
    undecided: int = 0
    levels: list[LevelStats] = field(default_factory=list)
    empty_targets: bool = False


def analyse_sort(db: Any, sort: SortConfig, nodes: list[PlaylistNode]) -> SortAnalysis:
    """Measure *sort* without writing anything."""
    chosen = select(nodes, sort.targets, sort.exclude)
    analysis = SortAnalysis(
        sort.name,
        levels=[
            LevelStats(lv.field.name, type(lv.grouping).__name__.lower()) for lv in sort.levels
        ],
        empty_targets=not chosen,
    )

    for node in chosen:
        songs = db.get_playlist_songs(PlaylistID=node.id).all()
        if len(songs) < 2:
            continue
        analysis.playlists += 1
        ordered = sort_entries(build_entries(songs, sort), sort)
        analysis.tracks += len(ordered)

        for entry in ordered:
            for index, label in enumerate(entry.labels):
                stats = analysis.levels[index]
                stats.groups[label] += 1
                if label == "-":
                    stats.blank += 1

        # The first level whose label differs is the one that placed the pair.
        for first, second in pairwise(ordered):
            analysis.pairs += 1
            for index, (left, right) in enumerate(zip(first.labels, second.labels, strict=True)):
                if left != right:
                    analysis.levels[index].decided += 1
                    break
            else:
                analysis.undecided += 1

    return analysis


def analyse(db: Any, config: Config, nodes: list[PlaylistNode]) -> list[SortAnalysis]:
    """Measure every enabled sort in *config*."""
    return [analyse_sort(db, s, nodes) for s in config.sorts if s.enabled]


def _bar(fraction: float, width: int = 24) -> str:
    return "#" * round(fraction * width)


def format_analysis(analysis: SortAnalysis) -> str:
    """Render one analysis as a block of text."""
    out: list[str] = [f"\n{analysis.name}"]
    if analysis.empty_targets:
        out.append("  no playlists matched this sort's targets")
        return "\n".join(out)
    if not analysis.pairs:
        out.append("  matched playlists hold fewer than 2 tracks; nothing to order")
        return "\n".join(out)

    out.append(
        f"  {analysis.playlists} playlists, {analysis.tracks} tracks, "
        f"{analysis.pairs} adjacent pairs"
    )

    out.append("\n  Which level decides the order:")
    width = max(len(lv.name) for lv in analysis.levels)
    for position, stats in enumerate(analysis.levels, start=1):
        share = stats.decided / analysis.pairs
        out.append(
            f"    {position}. {stats.name:<{width}}  {stats.grouping:<9} "
            f"{stats.decided:>6}  {share:>5.1%}  {_bar(share)}"
        )
    share = analysis.undecided / analysis.pairs
    out.append(
        f"       {'undecided':<{width}}  {'':<9} {analysis.undecided:>6}  "
        f"{share:>5.1%}  {_bar(share)}"
    )
    if analysis.undecided:
        out.append("       (undecided pairs keep the order the playlist already had)")

    blanks = [lv for lv in analysis.levels if lv.blank]
    if blanks:
        out.append("\n  Tracks with no value for a level:")
        for stats in blanks:
            out.append(
                f"    {stats.name:<{width}}  {stats.blank:>6} / {analysis.tracks}  "
                f"{stats.blank / analysis.tracks:>5.1%}"
            )

    out.append("\n  Group sizes:")
    for stats in analysis.levels:
        shown = stats.groups.most_common(MAX_GROUPS_SHOWN)
        rendered = "  ".join(f"{label}:{count}" for label, count in shown)
        suffix = (
            f"  (+{len(stats.groups) - MAX_GROUPS_SHOWN} more)"
            if len(stats.groups) > MAX_GROUPS_SHOWN
            else ""
        )
        out.append(f"    {stats.name} ({stats.grouping}, {len(stats.groups)} groups)")
        out.append(f"      {rendered}{suffix}")
    return "\n".join(out)
