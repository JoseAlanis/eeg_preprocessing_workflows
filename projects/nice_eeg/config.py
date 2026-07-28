"""NICE-EEG: Starstim 32-channel @ 500 Hz, THINGS image-reconstruction task.

Everything specific to this study lives here. The ``eegqc`` library is driven
entirely by the ``DATASET`` below, so adding another study means copying this
directory and editing this file -- not touching the library.

Recordings are never copied into the repo. ``data`` beside this file is a
gitignored symlink to wherever they live; ``$NICE_EEG_DATA`` overrides it.
"""

from pathlib import Path

from eegqc import Dataset, MarkerProfile

HERE = Path(__file__).resolve().parent

# Cap order as written in the .info files (channel 1..32). All 10-20 labels, so
# they map straight onto the standard_1020 montage. Note it is not spatially
# sorted -- it runs right-hemisphere-first from P8, and column N of the .easy
# file and value N of the ImpVal files follow this same order.
CH_NAMES = [
    "P8", "T8", "CP6", "FC6", "F8", "F4", "C4", "P4", "AF4", "Fp2", "Fp1",
    "AF3", "Fz", "FC2", "Cz", "CP2", "PO3", "O1", "Oz", "O2", "PO4", "Pz",
    "CP1", "FC1", "P3", "C3", "F3", "F7", "FC5", "CP5", "T7", "P7",
]

# Trigger legend, from the experiment's PsychoPy marker stream. Codes 1-13, 20,
# 31, 40, 60-79, 90 and 91 are phase/block counters and are not used.
MARKERS = MarkerProfile(
    image_range=(1001, 1200),    # train image onsets; code -> THINGS category
    recall_range=(300, 310),     # recall/test images
    expected_n_image=200,
    expected_n_recall=10,
    image_offset=80,             # follows each onset by 4.242 s (+-9 ms)
    rest_eyes_open=50,           # ~8 per run, ~20 s each
    rest_eyes_closed=51,         # ~8 per run, ~40 s each
)

# ``*_eeg.xdf`` deliberately excludes the ``*_eeg_old*.xdf`` retakes.
GLOBS = {
    "edf": "*-recording.edf",
    "easy": "*-recording.easy",
    "nedf": "*-recording.nedf",
    "xdf": "*_eeg.xdf",
    "info": "*-recording.info",
    "mapping": "*_image_mapping.json",
}

DATASET = Dataset(
    name="nice_eeg",
    root=HERE / "data" / "data_eeg",
    env_var="NICE_EEG_DATA",
    report_dir=HERE / "reports",
    # Only the anonymised P0* participants. Earlier pilot sessions sit alongside
    # them under non-anonymous directory names and are deliberately never matched.
    subject_glob="P0*",
    ch_names=CH_NAMES,
    misc_names=("X", "Y", "Z"),      # 100 Hz accelerometer, upsampled into the EDF
    globs=GLOBS,
    markers=MARKERS,
    sfreq=500.0,
    effective_sfreq=500.026,
    montage="standard_1020",
    line_freq=50.0,
    signal_format="edf",             # labelled channels, real MNE Raw, fast
    trigger_formats=("xdf", "edf", "easy"),
    easy_trigger_col=35,             # 37 cols: 32 EEG (nV) | 3 accel | trig | ms
    notes=(
        "NIC recorded with every filter off, so 50 Hz mains and its 100 Hz "
        "harmonic are present at full amplitude.",
        "The hardware trigger line (edf/easy/nedf) drops and duplicates markers "
        "on some sessions, and one session's XDF is a 40.5 s stub, so the marker "
        "source is chosen per session by the trigger QC rather than assumed.",
        "Average referencing makes the 32-channel covariance rank-31; use "
        "rank-aware whitening if you whiten.",
    ),
)
