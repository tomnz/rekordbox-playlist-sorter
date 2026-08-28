# rbsorter

Automated Rekordbox playlist sorting. Define multi-parameter sort configurations
in YAML, target playlists by glob, preview the result, then apply it.

Built on [pyrekordbox](https://pyrekordbox.readthedocs.io/en/latest/).

---

## ⚠️ Read this before you run it with `--apply`

This tool writes to your live Rekordbox library. That database is not a
document you can merge or partially recover — if it is corrupted, the damage is
to your whole collection. The defaults are deliberately timid; please leave them
that way until you trust the output.

**Take your own backup first.** The automatic backup this tool makes is a
convenience, not a safety net you should rely on.

1. **Close Rekordbox before applying.** Rekordbox holds the SQLite database open
   and caches playlist contents in memory. If it is running when you write, it
   will overwrite your changes on exit at best, and interleave writes with yours
   at worst. `rbsorter` refuses to write while it detects Rekordbox running;
   `--force` overrides this and you should not need it.

2. **Dropbox / iCloud / OneDrive is the real hazard.** If your library lives in
   a synced folder, the sync client may upload the database mid-write, or push a
   remote copy over your local one. This produces `conflicted copy` files and can
   corrupt the database. **Pause syncing before applying**, and re-enable it once
   Rekordbox has reopened the library cleanly.

3. **Preview first.** `rbsorter` runs a dry run by default and writes nothing.
   Use `-v` to see the exact resulting order before committing.

4. **Verify in Rekordbox, on one playlist.** Point `targets` at a single
   unimportant playlist for your first apply. Open Rekordbox, confirm it looks
   right and the track count is unchanged, then widen the glob.

### What it will not do

- It **only reorders tracks within existing playlists.** It never adds, removes,
  renames, or deletes a track, playlist, or folder, and never edits track
  metadata.
- It **never sorts your whole library implicitly.** `targets` is mandatory and
  has no default. A global sort requires you to explicitly write `"**"`.
- It **skips folders and smart playlists.** A smart playlist's contents come
  from its query, so a stored order would not survive.
- Reordering uses pyrekordbox's `move_song_in_playlist`, which maintains
  Rekordbox's USN bookkeeping rather than writing `TrackNo` behind its back.

---

## Install

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

## Setup

```bash
cp config.yaml.example config.yaml
```

Then set `database.path`.

### Finding your database (and why the path is required)

pyrekordbox can autodetect the library on Windows and macOS. **It cannot on
Linux or WSL** — it reports `OS linux not supported!` and finds nothing. Under
WSL you must set `database.path` to the Windows location via `/mnt/`:

```yaml
database:
  path: "/mnt/c/Users/YOU/AppData/Roaming/Pioneer/rekordbox/master.db"
```

If it is not there, Rekordbox has been pointed elsewhere. The real location is
recorded as `masterDbDirectory`:

```bash
grep -ao 'masterDbDirectory[^/]*val="[^"]*"' \
  "/mnt/c/Users/YOU/AppData/Roaming/Pioneer/rekordbox6/rekordbox3.settings"
```

You can also override the configured path per-run with `--db`, which is the
easiest way to try a config against a **copy** of your library:

```bash
cp "/mnt/c/.../master.db" /tmp/master-copy.db
uv run rbsorter --db /tmp/master-copy.db -v
```

## Usage

```bash
uv run rbsorter                     # dry run against config.yaml
uv run rbsorter -v                  # dry run, showing every track's new position
uv run rbsorter --list-playlists    # every playlist path, for writing globs
uv run rbsorter --list-properties   # every sortable property
uv run rbsorter --apply             # commit (close Rekordbox first)
```

| Flag | Effect |
| --- | --- |
| `-c`, `--config` | Config file to use (default `config.yaml`) |
| `--db` | Override `database.path` for this run |
| `--apply` | Actually write changes |
| `--dry-run` | Force a preview even if the config allows writing |
| `--no-backup` | Skip the pre-write backup (not recommended) |
| `--force` | Write even if Rekordbox is running (dangerous) |
| `-v`, `--verbose` | Show per-track detail |

Exit codes: `0` success, `2` config/database error, `3` refused because
Rekordbox is running, `130` interrupted.

## Configuring a sort

```yaml
sorts:
  - name: "Vibe playlists by tempo band, then key"
    targets: ["Vibe/**"]
    exclude: ["Vibe/Late Night"]
    sort_by:
      - property: BPM
        group: {type: divisor, size: 10}
      - property: Key
        key_order: camelot
      - property: Rating
        direction: desc
```

Each entry in `sorts` is independent, so different configurations can target
different parts of your tree. Set `enabled: false` to keep one without running it.

### Targeting playlists

| Glob | Matches |
| --- | --- |
| `Vibe/Golden Hour` | that one playlist |
| `Vibe/*` | playlists directly inside `Vibe` |
| `Vibe/**` | everything under `Vibe`, at any depth |
| `Bass/T*p` | `Bass/Trap`, `Bass/Tp`, ... |
| `**` | the entire library — explicit opt-in only |

Matching is case-insensitive. `exclude` uses the same syntax and wins over
`targets`.

### Grouping: why you need it

`sort_by` is applied in order — but a level only has an effect where the levels
above it *tie*. Sorting on BPM then Key does nothing for Key, because no two
tracks share a BPM of exactly 124.03.

`group` fixes this by quantising a level so ties happen on purpose:

```yaml
  - property: BPM
    group: {type: divisor, size: 10}   # 120.4 and 128.9 now tie
  - property: Key                      # ...so Key decides between them
```

**Grouping never creates playlists.** It only changes what a level compares on;
the playlist stays a single flat list.

| `type` | For | Behaviour |
| --- | --- | --- |
| `exact` | any | Compare raw values. The default. |
| `divisor` | numbers | Fixed-width bands. `size: 10` → `[120-130)`. Add `offset: 5` → `[75-85)`, `[85-95)`. |
| `ranges` | numbers | Explicit lower-inclusive `bounds`, e.g. `[90, 128, 145]`. |
| `year` / `month` / `day` | dates | Truncate to that precision. |
| `key_number` | Key | Group `8A` with `8B`. |
| `key_mode` | Key | Group all minor together, all major together. |

### Per-level options

- `direction`: `asc` (default) or `desc`, independent per level.
- `key_order` (Key only): `camelot` (default) walks the wheel
  `1A, 1B, 2A, 2B ... 12B`, so neighbours mix harmonically. `by_mode` gives
  `1A ... 12A` then `1B ... 12B`.
- `missing` (per sort): where tracks with no value go — `last` (default) or
  `first`. Blanks stay on their chosen end regardless of `direction`.

The original playlist position is the final tiebreaker, so sorting is stable and
re-running an already-sorted playlist is a no-op.

### A note on musical keys

Rekordbox stores the key as free text in whichever notation the track was
analysed in, and **one library can hold several at once** — mixed libraries are
normal, not an edge case.

Notation is handled automatically and needs no configuration. Every key is
normalised onto the Camelot wheel before anything is compared:

| Stored as | Normalised to |
| --- | --- |
| `8A` (Camelot) | 8A |
| `Am` (classical) | 8A |
| `1m` (Open Key) | 8A |
| `F#m`, `Gbm` (enharmonic) | 11A |
| `Db`, `C major` | 3B, 8B |

Because they collapse to one scale, a track stored as `Am` sorts *among* the
`8A` tracks rather than in a separate classical run, and `key_number` grouping
treats them as the same key. Sorting the raw strings instead would both
segregate the notations and place `12A` before `3A`.

Note that `key_order` is a different axis: it chooses the ordering *strategy*
(`camelot` vs `by_mode`), not the input notation. Verbose output always shows
the normalised Camelot value, so a mixed playlist reads consistently.

### A note on dates

Rekordbox has three date fields that disagree, so they are exposed separately:

| Property | Source | Meaning |
| --- | --- | --- |
| `DateAdded` | `StockDate` | When the track was added to the library. **Usually the one you want** — it matches the Rekordbox browser column. |
| `DateCreated` | `DateCreated` | Creation date of the file on disk. |
| `DateAddedExact` | `created_at` | Database row insert time. Full timestamps, but on a migrated library most tracks share one bulk-import instant, making it near-useless for sorting. |

## Development

```bash
uv run pytest          # tests
uv run ruff check .    # lint
uv run ruff format .   # format
uv run mypy            # type check
uv run pre-commit install
```

The test suite uses duck-typed doubles for the pyrekordbox ORM rows, so it needs
no Rekordbox installation or database to run.
