# rekordbox-playlist-sorter

[![CI](https://github.com/tomnz/rekordbox-playlist-sorter/actions/workflows/ci.yml/badge.svg)](https://github.com/tomnz/rekordbox-playlist-sorter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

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
   at worst. `rekordbox-playlist-sorter` refuses to write while it detects Rekordbox running;
   `--force` overrides this and you should not need it.

2. **Dropbox / iCloud / OneDrive is the real hazard.** If your library lives in
   a synced folder, the sync client may upload the database mid-write, or push a
   remote copy over your local one. This produces `conflicted copy` files and can
   corrupt the database. **Pause syncing before applying**, and re-enable it once
   Rekordbox has reopened the library cleanly.

3. **Preview first.** `rekordbox-playlist-sorter` runs a dry run by default and writes nothing.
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
uv run rekordbox-playlist-sorter --db /tmp/master-copy.db -v
```

## Usage

```bash
uv run rekordbox-playlist-sorter                     # dry run against config.yaml
uv run rekordbox-playlist-sorter -v                  # dry run, showing every track's new position
uv run rekordbox-playlist-sorter --list-playlists    # every playlist path, for writing globs
uv run rekordbox-playlist-sorter --list-properties   # every sortable property
uv run rekordbox-playlist-sorter --apply             # commit (close Rekordbox first)
```

| Flag | Effect |
| --- | --- |
| `-c`, `--config` | Config file to use (default `config.yaml`) |
| `--db` | Override `database.path` for this run |
| `--apply` | Actually write changes |
| `--dry-run` | Force a preview even if the config allows writing |
| `--no-backup` | Skip the pre-write backup (not recommended) |
| `--force` | Write even if Rekordbox is running (dangerous) |
| `--analyze` | Report which levels actually decide the order, then exit |
| `-v`, `--verbose` | Show per-track detail |

Exit codes: `0` success, `2` config error, `3` the database could not be used
(Rekordbox is running, the file is locked, or it is unreadable), `130`
interrupted.

### "cannot read the Rekordbox database"

Rekordbox holds a lock on `master.db` while it runs, so even a preview can fail
to read it. Under WSL this surfaces as `disk I/O error` rather than the
`database is locked` you would see natively — same cause, different wording.

Close Rekordbox, or preview against a copy:

```bash
cp "/mnt/c/.../master.db" /tmp/master.db
uv run rekordbox-playlist-sorter --db /tmp/master.db
```

A copy previews correctly, but anything written to it never reaches Rekordbox.

The same message appears if the file is truncated or corrupt — most likely a
sync client that has not finished writing it. In that case let the sync settle
and compare the file size against the backups next to it; do not copy it, as
that only duplicates the damage.

## Tuning a config with `--analyze`

A multi-level sort is hard to reason about: a level below a near-unique
property never runs, and a level whose property is mostly blank does less than
it looks like it does. `--analyze` measures both against your actual library,
without writing anything.

```
uv run rekordbox-playlist-sorter --analyze
```

```
  Which level decides the order:
    1. BPM        ranges       120   4.6%  #
    2. Key        exact        807  31.1%  #######
    3. Color      exact        565  21.8%  #####
       undecided               248   9.6%  ##

  Tracks with no value for a level:
    Color         858 / 2615  32.8%

  Group sizes:
    BPM (ranges, 10 groups)
      118-128:1285  128-135:426  135-145:232  ...
```

Read it as three questions:

- **Is a level pulling its weight?** A level near 0% is being starved by the
  levels above it — either it is redundant, or the level above needs a `group`.
- **Does it have data to work with?** A property blank on a third of your
  tracks only orders the other two thirds; the rest land wherever `missing`
  says.
- **Are the groups the size you meant?** Group sizes come from your real
  distribution, so `ranges` bounds can be chosen from what is actually there.

A high `undecided` figure means those pairs keep whatever order the playlist
already had. That is stable and minimises movement, but it also means the
result is not reproducible from an arbitrary starting order — add a final
level such as `Artist` or `DateAdded` if you want the sort fully determined.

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

## Sortable properties

`uv run rekordbox-playlist-sorter --list-properties` prints this list from the running build.

Names ignore case, spaces, underscores and hyphens, so `DateAdded`,
`Date Added` and `date_added` all resolve to the same property. Aliases exist
for Rekordbox's own column names and for the obvious alternatives.

Type determines which groupings apply: `divisor` and `ranges` need a `number`,
`year`/`month`/`day` need a `date`, and `key_number`/`key_mode` need `Key`.

### Mix-critical

| Property | Type | Also accepted | Notes |
| --- | --- | --- | --- |
| `BPM` | number | `Tempo` | Tempo in BPM. |
| `Key` | key | `Tone` | Musical key. Camelot, Open Key and classical notation are all normalised. |
| `Rating` | number | `Stars` | Star rating 1-5. Unrated tracks count as missing. |
| `Color` | text | `Colour`, `ColorLabel` | Colour label, ordered as Rekordbox orders it. |
| `Comments` | text | `Comment`, `Commnt`, `MyTagComment` | Comment field. |

### Text

| Property | Type | Also accepted | Notes |
| --- | --- | --- | --- |
| `Title` | text | `Name`, `TrackName`, `TrackTitle`, `SongTitle` | Track title. |
| `Artist` | text | — | Artist name. |
| `Album` | text | `AlbumTitle` | Album name. |
| `Genre` | text | — | Genre name. |
| `Label` | text | `RecordLabel` | Record label. |
| `Remixer` | text | — | Remixer name. |
| `Composer` | text | — | Composer name. |
| `OriginalArtist` | text | `OrgArtist` | Original artist, when tagged. |
| `Lyricist` | text | — | Lyricist, when tagged. |
| `Subtitle` | text | `Mix`, `MixName` | Subtitle, e.g. 'Original Mix' or 'Extended Mix'. |
| `ISRC` | text | — | ISRC recording identifier, when tagged. |

### Dates

| Property | Type | Also accepted | Notes |
| --- | --- | --- | --- |
| `DateAdded` | date | `StockDate`, `Added` | Date the track was added to the library. Matches the Rekordbox column. |
| `DateCreated` | date | `FileDate` | Creation date of the file on disk. |
| `DateAddedExact` | date | `CreatedAt` | Database row insert time. On a migrated library this is a bulk-import timestamp, so it is near-unique and rarely what you want. |
| `ReleaseDate` | date | — | Release date, when tagged. |
| `Year` | number | `ReleaseYear` | Release year. |

### Numbers and file info

| Property | Type | Also accepted | Notes |
| --- | --- | --- | --- |
| `Time` | number | `Duration`, `Length`, `TrackTime` | Track length in seconds. |
| `PlayCount` | number | `DJPlayCount`, `Plays` | Times played in Rekordbox. Never-played counts as 0. |
| `TrackNumber` | number | `TrackNo`, `Track` | Track number within its album. |
| `DiscNumber` | number | `DiscNo`, `Disc` | Disc number within its album. |
| `BitRate` | number | — | Bitrate in kbps. |
| `BitDepth` | number | — | Bit depth in bits. |
| `SampleRate` | number | — | Sample rate in Hz. |
| `FileSize` | number | `Size` | File size in bytes. |
| `FileType` | text | `Format`, `Kind` | File format, e.g. mp3, wav, flac. |
| `FileName` | text | — | File name on disk. |
| `FilePath` | text | `FolderPath`, `Location`, `Path` | Full path to the file on disk. |

### Grouping: why you need it

`sort_by` is applied in order, and **a level only has an effect where the levels
above it tie.** How often that happens depends entirely on the property:

- Sort by `Title` first and nothing below it will ever run — titles are close to
  unique, so there is never a tie to break.
- Sort by `BPM` first and lower levels *do* get a say, because exact BPM
  collisions are common (whole-number tempos like 124 or 140 are everywhere).
  But they only apply between tracks at the *identical* tempo: 124.0 and 124.5
  are still ordered by BPM alone, and `Key` never gets to compare them.

`group` lets you decide where ties happen instead of leaving it to the data. It
quantises a level so that a whole *range* of values compares equal:

```yaml
  - property: BPM
    group: {type: divisor, size: 10}   # everything in 120-130 now ties
  - property: Key                      # ...so Key orders the entire band
```

Without the `group`, that config sorts strictly by tempo and only breaks exact
ties by key. With it, you get tempo *bands* that are internally mixed by key —
usually what you actually want.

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
