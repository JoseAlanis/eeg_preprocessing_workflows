"""Step through the import of one recording, cell by cell (``# %%``).

The batch equivalent is ``00_import_data.py``, which runs this for every subject
and writes an HTML report instead of printing.
"""

# %%
import sys
from pathlib import Path

import mne

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import DATASET

from eegqc import build_report, read_info_channels, validate_recording

mne.set_log_level("WARNING")

SUBJECT = "P04"

# %%
# which files this session has
exports = DATASET.find_exports(SUBJECT)
for kind, path in exports.items():
    print(f"{kind:8s} {path.name}  ({path.stat().st_size / 1e6:.0f} MB)")

# %%
# Which export carries intact triggers is decided by measurement, not by a
# hardcoded table: every trigger-bearing format is read and scored against the
# expected 200 image + 10 recall profile. Reading the .easy and .xdf is slow.
qc = validate_recording(DATASET, SUBJECT)
print(qc.report())

# %%
# import data -- signal from the EDF (labelled channels, real MNE Raw)
raw = DATASET.read_raw(SUBJECT, preload=False)

# %%
# print data info, channel names, sampling frequency, etc.
print(raw)
print(f"\nrecorded       {raw.info['meas_date']:%Y-%m-%d %H:%M}")
print(f"sampling rate  {raw.info['sfreq']:g} Hz")
print(f"duration       {raw.times[-1] / 60:.1f} min ({raw.n_times} samples)")
print(f"channels       {raw.info['nchan']}")
print(f"EEG channels   {DATASET.eeg_channels(raw)}")

# %%
# channel order -- the amplifier order is not spatially sorted (P8, T8, CP6, ...)
# and is what column N of the .easy file and value N of ImpVal refer to.
print(f"{'#':>3} {'.info':>6} {'EDF':>6} {'config':>7}")
for i, (info_ch, edf_ch, expected) in enumerate(
    zip(read_info_channels(exports["info"]),
        DATASET.eeg_channels(raw),
        DATASET.ch_names),
    start=1,
):
    flag = "" if info_ch == edf_ch == expected else "  <-- MISMATCH"
    print(f"{i:>3} {info_ch:>6} {edf_ch:>6} {expected:>7}{flag}")

DATASET.check_channel_order(raw, exports["info"])  # raises if they disagree

# %%
# montage -- read_raw already applied it; confirm the positions landed
print(f"montage: {len(raw.get_montage().ch_names)} channel positions")
raw.plot_sensors(show_names=True)

# %%
# attach events from whichever export won the QC
values, onsets = qc.best_markers()
raw.set_annotations(DATASET.as_annotations(values, onsets))
print(f"{len(values)} markers from {qc.best_source}")

mapping = DATASET.read_image_mapping(SUBJECT)
print(f"{len(mapping)} THINGS categories in the stimulus set")
print("first image trials:",
      [(round(float(o), 1), mapping[int(v)])
       for v, o in zip(values, onsets) if int(v) in mapping][:5])

# %%
# electrode impedances from the last usable measurement before the recording
impedances, source = DATASET.read_impedances(SUBJECT)
print(source)
print({ch: f"{ohms / 1000:.1f} kOhm" for ch, ohms in impedances.items()})

# %%
# the whole thing as a report
build_report(DATASET, SUBJECT)
