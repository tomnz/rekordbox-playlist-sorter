"""YAML configuration loading and validation.

Validation is strict and fails before anything touches the database: a typo in
a property name should stop the run, not silently sort on nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from rekordbox_playlist_sorter.fields import Field, get_field
from rekordbox_playlist_sorter.grouping import (
    DatePart,
    Divisor,
    Exact,
    Grouping,
    KeyGrouping,
    Ranges,
)

VALID_DIRECTIONS = ("asc", "desc")
VALID_MISSING = ("first", "last")
VALID_KEY_ORDERS = ("camelot", "by_mode")


class ConfigError(Exception):
    """Raised for any malformed configuration, with a path to the offending key."""


def _require(mapping: Any, where: str) -> dict[str, Any]:
    if not isinstance(mapping, dict):
        raise ConfigError(f"{where}: expected a mapping, got {type(mapping).__name__}")
    return mapping


def _str_list(value: Any, where: str) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return list(value)
    raise ConfigError(f"{where}: expected a string or list of strings")


def _unknown(mapping: dict[str, Any], allowed: set[str], where: str) -> None:
    if extra := set(mapping) - allowed:
        raise ConfigError(f"{where}: unknown option(s) {sorted(extra)}; allowed: {sorted(allowed)}")


@dataclass(frozen=True)
class SortLevel:
    """One level of a multi-parameter sort."""

    field: Field
    grouping: Grouping
    descending: bool
    key_order: str = "camelot"


@dataclass(frozen=True)
class SortConfig:
    """A named sorting configuration targeting a set of playlists."""

    name: str
    targets: list[str]
    levels: list[SortLevel]
    exclude: list[str] = field(default_factory=list)
    missing: str = "last"
    enabled: bool = True


@dataclass(frozen=True)
class DatabaseConfig:
    path: Path | None = None
    key: str | None = None


@dataclass(frozen=True)
class Options:
    dry_run: bool = True
    backup: bool = True
    backup_dir: Path = Path("./backups")
    require_rekordbox_closed: bool = True


@dataclass(frozen=True)
class Config:
    database: DatabaseConfig
    options: Options
    sorts: list[SortConfig]


def _parse_grouping(raw: Any, fld: Field, where: str) -> Grouping:
    """Build a :class:`Grouping` from the ``group`` block of a sort level."""
    if raw is None:
        return Exact()
    if isinstance(raw, str):
        raw = {"type": raw}
    mapping = _require(raw, where)
    kind = mapping.get("type")
    if not isinstance(kind, str):
        raise ConfigError(f"{where}.type: required, must be a string")

    if kind == "exact":
        _unknown(mapping, {"type"}, where)
        return Exact()

    if kind == "divisor":
        _unknown(mapping, {"type", "size", "offset"}, where)
        size = mapping.get("size")
        if not isinstance(size, (int, float)) or isinstance(size, bool) or size <= 0:
            raise ConfigError(f"{where}.size: required, must be a positive number")
        offset = mapping.get("offset", 0.0)
        if not isinstance(offset, (int, float)) or isinstance(offset, bool):
            raise ConfigError(f"{where}.offset: must be a number")
        if fld.kind != "number":
            raise ConfigError(
                f"{where}: 'divisor' needs a numeric property, {fld.name} is {fld.kind}"
            )
        return Divisor(float(size), float(offset))

    if kind in ("year", "month", "day"):
        _unknown(mapping, {"type"}, where)
        if fld.kind != "date":
            raise ConfigError(f"{where}: '{kind}' needs a date property, {fld.name} is {fld.kind}")
        return DatePart(kind)

    if kind == "ranges":
        _unknown(mapping, {"type", "bounds"}, where)
        bounds = mapping.get("bounds")
        if not isinstance(bounds, list) or not bounds:
            raise ConfigError(f"{where}.bounds: required, must be a non-empty list of numbers")
        if any(not isinstance(b, (int, float)) or isinstance(b, bool) for b in bounds):
            raise ConfigError(f"{where}.bounds: all entries must be numbers")
        if list(bounds) != sorted(bounds):
            raise ConfigError(f"{where}.bounds: must be in ascending order")
        if fld.kind != "number":
            raise ConfigError(
                f"{where}: 'ranges' needs a numeric property, {fld.name} is {fld.kind}"
            )
        return Ranges(tuple(float(b) for b in bounds))

    if kind in ("key_number", "key_mode"):
        _unknown(mapping, {"type"}, where)
        if fld.kind != "key":
            raise ConfigError(f"{where}: '{kind}' needs the Key property, got {fld.name}")
        return KeyGrouping("number" if kind == "key_number" else "mode")

    raise ConfigError(
        f"{where}.type: unknown grouping {kind!r}; expected one of exact, divisor, "
        "year, month, day, ranges, key_number, key_mode"
    )


def _parse_level(raw: Any, index: int, where: str) -> SortLevel:
    mapping = _require(raw, f"{where}[{index}]")
    _unknown(mapping, {"property", "group", "direction", "key_order"}, f"{where}[{index}]")

    name = mapping.get("property")
    if not isinstance(name, str):
        raise ConfigError(f"{where}[{index}].property: required, must be a string")
    try:
        fld = get_field(name)
    except KeyError as exc:
        raise ConfigError(f"{where}[{index}].property: {exc.args[0]}") from exc

    direction = mapping.get("direction", "asc")
    if direction not in VALID_DIRECTIONS:
        raise ConfigError(f"{where}[{index}].direction: must be one of {VALID_DIRECTIONS}")

    key_order = mapping.get("key_order", "camelot")
    if key_order not in VALID_KEY_ORDERS:
        raise ConfigError(f"{where}[{index}].key_order: must be one of {VALID_KEY_ORDERS}")
    if "key_order" in mapping and fld.kind != "key":
        raise ConfigError(f"{where}[{index}].key_order: only valid on the Key property")

    grouping = _parse_grouping(mapping.get("group"), fld, f"{where}[{index}].group")
    return SortLevel(fld, grouping, direction == "desc", key_order)


def _parse_sort(raw: Any, index: int) -> SortConfig:
    where = f"sorts[{index}]"
    mapping = _require(raw, where)
    _unknown(mapping, {"name", "targets", "exclude", "sort_by", "missing", "enabled"}, where)

    name = mapping.get("name", f"sort {index + 1}")
    if not isinstance(name, str):
        raise ConfigError(f"{where}.name: must be a string")

    if "targets" not in mapping:
        raise ConfigError(f"{where}.targets: required -- there is no implicit global target")
    targets = _str_list(mapping["targets"], f"{where}.targets")
    if not targets:
        raise ConfigError(f"{where}.targets: must name at least one glob")

    exclude = (
        _str_list(mapping.get("exclude", []), f"{where}.exclude") if "exclude" in mapping else []
    )

    raw_levels = mapping.get("sort_by")
    if not isinstance(raw_levels, list) or not raw_levels:
        raise ConfigError(f"{where}.sort_by: required, must be a non-empty list")
    levels = [_parse_level(level, i, f"{where}.sort_by") for i, level in enumerate(raw_levels)]

    missing = mapping.get("missing", "last")
    if missing not in VALID_MISSING:
        raise ConfigError(f"{where}.missing: must be one of {VALID_MISSING}")

    enabled = mapping.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ConfigError(f"{where}.enabled: must be true or false")

    return SortConfig(name, targets, levels, exclude, missing, enabled)


def parse(data: Any) -> Config:
    """Validate a parsed YAML document into a :class:`Config`."""
    mapping = _require(data, "config")
    _unknown(mapping, {"database", "options", "sorts"}, "config")

    raw_db = _require(mapping.get("database", {}) or {}, "database")
    _unknown(raw_db, {"path", "key"}, "database")
    db_path = raw_db.get("path")
    database = DatabaseConfig(
        Path(db_path).expanduser() if db_path else None,
        raw_db.get("key") or None,
    )

    raw_opts = _require(mapping.get("options", {}) or {}, "options")
    _unknown(raw_opts, {"dry_run", "backup", "backup_dir", "require_rekordbox_closed"}, "options")
    for flag in ("dry_run", "backup", "require_rekordbox_closed"):
        if flag in raw_opts and not isinstance(raw_opts[flag], bool):
            raise ConfigError(f"options.{flag}: must be true or false")
    options = Options(
        bool(raw_opts.get("dry_run", True)),
        bool(raw_opts.get("backup", True)),
        Path(str(raw_opts.get("backup_dir", "./backups"))).expanduser(),
        bool(raw_opts.get("require_rekordbox_closed", True)),
    )

    raw_sorts = mapping.get("sorts")
    if not isinstance(raw_sorts, list) or not raw_sorts:
        raise ConfigError("sorts: required, must be a non-empty list")
    sorts = [_parse_sort(s, i) for i, s in enumerate(raw_sorts)]
    return Config(database, options, sorts)


def load(path: Path) -> Config:
    """Read and validate a config file."""
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML: {exc}") from exc
    if data is None:
        raise ConfigError(f"{path}: file is empty")
    return parse(data)
