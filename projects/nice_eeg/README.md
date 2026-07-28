# nice_eeg

Neuroelectrics Starstim 32 recordings for the THINGS image-reconstruction task.
Described to the library by [`config.py`](config.py).

## Setup

The recordings are never copied into the repo. `eegqc` looks for them at
`data/data_eeg/<subject>/` beside this file:

```bash
ln -sfn <path-to>/NICE-EEG/data projects/nice_eeg/data
```

`$NICE_EEG_DATA` overrides the symlink if you'd rather point at the directory
directly. A relative symlink target keeps working as long as the two trees stay
in the same relative position; use an absolute path otherwise.

## Usage

```bash
uv run python projects/nice_eeg/00_import_data.py            # all subjects
uv run python projects/nice_eeg/00_import_data.py P04 P05    # selected
uv run python -m eegqc.trigger_qc projects/nice_eeg -v       # QC only, no figures
```

Reports land in `reports/<subject>_qc.html`. `explore_subject.py` walks the same
import one `# %%` cell at a time.

## The data

Four sessions: `P04`, `P05`, `P06`, `P07`. Earlier pilot sessions sit alongside
them on disk under non-anonymous directory names; `subject_glob="P0*"` means they
are never read and never named here.

| | |
|---|---|
| Amplifier | Neuroelectrics Starstim 32 (EEG-only mode, WiFi), NIC 2.1.4.1 |
| Channels | 32 EEG, 10-20 labels, cap order in the `.info` header; + 3-axis accelerometer @ 100 Hz |
| Sampling rate | 500 Hz nominal (500.026 Hz effective) |
| Recording length | 36-43 min per session |
| Filters | **none applied on-line** -- 50 Hz mains and its 100 Hz harmonic are present and strong |
| Task | 200 THINGS image onsets (160 unique categories) + 10 recall trials, preceded by a resting block (8x eyes-open ~20 s, 8x eyes-closed ~40 s) |

All four sessions yield the full 200 image onsets, 10 recall trials and 8 + 8
resting markers. Don't hardcode the resting-block count anyway -- one of the pilot
sessions came in at 6 eyes-open / 7 eyes-closed.

Each session is exported in several formats carrying the same signal (equivalent
in the 1-40 Hz band):

| Format | Contents |
|---|---|
| `*-recording.edf` | 32 EEG (uV) + X/Y/Z accel; annotations are `Trigger#<int>` strings, needs `encoding="latin1"` |
| `*-recording.easy` | plain text, 37 tab-separated columns: 32 EEG (nV) \| 3 accel \| trigger \| unix-ms timestamp |
| `*-recording.nedf` | NIC binary; `mne.io.read_raw_nedf` gives labelled channels + an `STI 014` stim channel |
| `*_eeg.xdf` | LabRecorder/LSL: EEG stream + PsychoPy marker stream (`*_eeg_old*.xdf` are retakes -- skipped by the glob) |
| `*-recording.info` | text header: cap order, sampling rate, units, filter settings |
| `*_ImpVal.txt` | one impedance measurement per file, 32 values in ohms, timestamped in the filename |
| `*_image_mapping.json` | trigger code -> THINGS category/image path, block structure, recall set |
| `*.csv` / `*.log` / `*.psydat` | PsychoPy behavioural output (not present for every subject) |

### Triggers

| Code | Meaning |
|---|---|
| 1001-1200 | train image onset (code -> category via `image_mapping.json`) |
| 300-310 | recall/test image |
| 80 | image offset; follows each onset by 4.242 s (+-9 ms) |
| 50 / 51 | resting block: eyes-open / eyes-closed onset |
| 1-13, 20, 31, 40, 60-79, 90, 91 | phase / block counters |

**Event sources are not interchangeable.** The hardware trigger line
(`edf`/`easy`/`nedf`) dropped markers on some sessions, so the XDF is normally
canonical -- except for **P05, whose XDF is a 40.5 s stub** (LabRecorder stopped
early; 20 249 EEG samples and 41 markers, all code `3`). For P05 both the signal
and the events have to come from the EDF/`.easy`.

The XDF also carries *two* marker streams with the same content: PsychoPy's own
outlet (`eeg_recon_pyexp`, what was sent) and NIC's WiFi relay
(`eeg_recon_pyexp-Markers`, what the amplifier received). They agree on all four
sessions; the reader prefers the sent stream and flags disagreement as garbled.

Rather than hardcode any of this, `eegqc.trigger_qc` reads every trigger-bearing
export, scores each against the profile in `config.py`, and exposes the winner as
`qc.best_source`. The verdicts it derives were cross-checked against an earlier,
project-specific pipeline that had been validated by hand, and they agree:

| Subject | xdf | edf | easy | chosen |
|---|---|---|---|---|
| P04 | PASS | 5/200, 12 garbled | 100/200 | `xdf` |
| P05 | 0/200 (40.5 s stub) | PASS | PASS | `edf` |
| P06 | PASS | PASS | PASS | `xdf` |
| P07 | PASS | 8/200, 8 garbled | 124/200 | `xdf` |

### Other things to know

- Average referencing makes the 32-channel covariance **rank-31**; whitening
  needs to be rank-aware or the near-zero directions blow up.
- Two EDF read warnings are expected: a record-count/file-size mismatch (the
  recording wasn't stopped cleanly) and differing per-channel highpass settings.
- Names still appear upstream, outside this repo: some session directories and a
  few filenames and JSON fields carry experimenter-entered first names. Nothing
  here reads or prints them, but the pseudonymisation isn't complete at source.
