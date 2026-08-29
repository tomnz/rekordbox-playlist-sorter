"""Playlist tree resolution and glob matching.

Rekordbox stores playlists as a flat table with ``ParentID`` links. We flatten
that into ``Folder/Sub/Playlist`` paths so a config can target them by glob.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Final

#: ``DjmdPlaylist.Attribute`` values.
ATTR_PLAYLIST: Final = 0
ATTR_FOLDER: Final = 1
ATTR_SMART: Final = 4


@dataclass(frozen=True)
class PlaylistNode:
    """One playlist or folder, with its full path from the tree root."""

    id: str
    name: str
    path: str
    attribute: int
    row: Any

    @property
    def is_folder(self) -> bool:
        return self.attribute == ATTR_FOLDER

    @property
    def is_smart(self) -> bool:
        return self.attribute == ATTR_SMART

    @property
    def is_sortable(self) -> bool:
        """Only ordinary playlists can be reordered.

        Folders hold no tracks, and a smart playlist's contents are recomputed
        from its query -- writing a track order into one would not survive.
        """
        return self.attribute == ATTR_PLAYLIST


def build_tree(rows: list[Any]) -> list[PlaylistNode]:
    """Turn flat ``DjmdPlaylist`` rows into path-carrying nodes."""
    by_id = {row.ID: row for row in rows}
    nodes: list[PlaylistNode] = []
    for row in rows:
        parts: list[str] = []
        current: Any = row
        seen: set[str] = set()
        while current is not None and current.ID not in seen:
            seen.add(current.ID)
            parts.append(current.Name)
            parent_id = current.ParentID
            if parent_id in (None, "", "root", "0"):
                break
            current = by_id.get(parent_id)
        path = "/".join(reversed(parts))
        nodes.append(PlaylistNode(row.ID, row.Name, path, row.Attribute or 0, row))
    return nodes


def _compile(pattern: str) -> re.Pattern[str]:
    """Compile a playlist glob into a regex.

    ``*`` matches within a single path segment, ``**`` spans segments, and ``?``
    matches one character. Matching is case-insensitive, because Rekordbox
    playlist names are not case-sensitive in practice.
    """
    out: list[str] = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "*":
            if pattern.startswith("**", index):
                index += 2
                # "a/**" should match everything beneath a/, at any depth.
                if pattern.startswith("/", index):
                    index += 1
                    out.append("(?:.+/)?")
                else:
                    out.append(".*")
                continue
            out.append("[^/]*")
        elif char == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(char))
        index += 1
    return re.compile(f"^{''.join(out)}$", re.IGNORECASE)


def matches(path: str, pattern: str) -> bool:
    """Whether a playlist *path* satisfies a single glob *pattern*."""
    return _compile(pattern).search(path) is not None


def select(
    nodes: list[PlaylistNode], targets: list[str], exclude: list[str] | None = None
) -> list[PlaylistNode]:
    """Resolve globs to the sortable playlists they name.

    Folders and smart playlists are dropped even when a glob matches them: a
    glob like ``Vibe/**`` names a region of the tree, not a promise that every
    node in it can be reordered.
    """
    excluded = exclude or []
    chosen = [
        node
        for node in nodes
        if node.is_sortable
        and any(matches(node.path, t) for t in targets)
        and not any(matches(node.path, e) for e in excluded)
    ]
    return sorted(chosen, key=lambda n: n.path.lower())
