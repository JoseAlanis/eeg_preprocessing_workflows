# eeg_preprocessing_workflows

EEG import and quality-control workflows, built so the machinery is reusable and
each study is just a config.

`eegqc` is study-agnostic: a `Dataset` object says where the recordings are, what
the cap is and what the trigger stream should contain, and the QC and reporting
work off that. Studies live under [`projects/`](projects/README.md), one directory
each, holding their own config, data symlink, scripts and reports.

```
src/eegqc/          reusable library
projects/<name>/    one study: config.py, data symlink, scripts, reports
```

## Setup

```bash
uv sync             # installs eegqc in editable mode
```

Then point a project at its recordings -- see that project's README. Nothing is
ever copied into the repo; data live behind a gitignored symlink or an
environment variable.

## Usage

```bash
uv run python projects/nice_eeg/00_import_data.py         # a QC report per subject
uv run python -m eegqc.trigger_qc projects/nice_eeg -v    # trigger QC only
uv run python -m eegqc.report projects/nice_eeg P04       # one report
```

From Python:

```python
from eegqc import load_dataset, validate_recording, build_report

dataset = load_dataset("projects/nice_eeg")

qc = validate_recording(dataset, "P05")
print(qc.best_source)              # which export the events should come from
values, onsets = qc.best_markers()

raw = dataset.read_raw("P05")
build_report(dataset, "P05")
```

## What the QC does

Sessions are often exported in several formats that should carry the same
markers -- the experiment's own LSL stream (what was sent) and amplifier exports
of the hardware trigger line (what was captured). In practice they disagree:
onsets get dropped, annotations get corrupted by stale buffer bytes, trigger
columns fire spurious pulses, recorders stop early.

So rather than trusting one format or maintaining a per-session table, every
available export is read and scored against the study's expected marker profile,
and the best source is chosen by measurement. Adding a session classifies itself.

Each subject then gets an HTML report for manual validation: session facts and
dataset caveats, the per-export trigger verdict, the channel order compared three
ways, electrode impedances, sensor positions, the PSD with mains harmonics marked,
the event timeline, and a raw excerpt.

## Layout

| Path | What it is |
|---|---|
| `src/eegqc/dataset.py` | `Dataset` and `MarkerProfile` -- the config interface |
| `src/eegqc/readers.py` | format readers: NIC `.edf`/`.easy`/`.nedf`/`.info`/`ImpVal`, LSL `.xdf` |
| `src/eegqc/trigger_qc.py` | marker scoring, `validate_recording`, CLI |
| `src/eegqc/report.py` | `build_report` / `build_reports` -- the HTML report |
| `src/eegqc/projects.py` | loading a project's `config.py` by path |
| `projects/` | one directory per study -- see [projects/README.md](projects/README.md) |

Adding a study means writing a `config.py`, not editing the library. See
[projects/README.md](projects/README.md) for what that involves and the two cases
where the library does need extending.
