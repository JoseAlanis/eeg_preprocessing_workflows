# Projects

One directory per study. Each is self-contained:

```
projects/<name>/
    config.py            # DATASET -- the only file the library reads
    data -> ...          # gitignored symlink to the recordings
    reports/             # generated HTML QC reports (gitignored)
    00_import_data.py    # batch entry point
    explore_subject.py   # the same import, cell by cell
    README.md            # what the data are, what to watch out for
```

Nothing here is imported as a package. `config.py` is loaded by path, so a project
directory can hold its own scripts, symlink and outputs without packaging
ceremony. `eegqc.discover()` lists every directory containing a `config.py`.

## Adding a project

1. `cp -r projects/nice_eeg projects/<name>` and delete the `data` symlink,
   `reports/` and the dataset-specific parts of the README.
2. Point `data` at the new recordings (or set the config's `env_var`).
3. Edit `config.py`: the cap (`ch_names`), the file patterns (`globs`), the
   trigger profile (`MarkerProfile`), and the sampling/montage/line-frequency
   fields. Only `name`, `root`, `ch_names`, `globs` and `markers` are required.
4. Run `python projects/<name>/00_import_data.py` and read the reports.

## When the experiment doesn't fit

`MarkerProfile` describes one shape: stimulus onsets, optionally with a recall
block and rest markers. Change the experiment and that shape changes with it — so
the QC asks the *protocol object*, not the library, what a complete run looks
like. `MarkerProfile` is just the implementation that ships with it.

A protocol is any object with four members (`eegqc.Protocol` documents them, and
`isinstance` works against it):

| Member | Answers |
|---|---|
| `categorise(value)` | one trigger value -> a category name |
| `categories` | every category -> MNE event id, in display order |
| `required()` | category -> how many a complete run must have; drives PASS/FAIL |
| `check(values, n_garbled)` | the stream -> a list of problems; empty means intact |

Define one in your `config.py` and pass it as `markers=`. Nothing else changes:
the QC table grows one column per `required()` category, the report's marker
breakdown follows `categories`, and `FormatReport` stores counts by name, so no
part of the library assumes "images" or "recall" exist. For an oddball you'd
return `{"standard": 400, "deviant": 80}` from `required()` and get exactly those
columns.

Optional extras, used if present: `counts(values)` (a faster path than calling
`categorise` per marker) and `reference_counts()` (counts shown for context but
not enforced — this is how image *offsets* are displayed without a missing offset
failing the export).

The other reason to touch the library is **a format it can't read**: add a reader
to `eegqc.readers.MARKER_READERS` returning `(values, onsets_s, n_garbled)`, list
it in `trigger_formats`, and it is scored automatically.

## Current projects

| Project | Data | Subjects |
|---|---|---|
| [`nice_eeg`](nice_eeg/README.md) | Neuroelectrics Starstim 32 @ 500 Hz, THINGS image-reconstruction task | `P04`-`P07` |
