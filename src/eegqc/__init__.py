"""Reusable EEG import + QC machinery, driven by a per-project dataset config.

The library is study-agnostic: a :class:`~eegqc.dataset.Dataset` describes where
the recordings are, what the cap is and what the trigger stream should contain,
and everything else works off that. Each study lives in its own directory under
``projects/`` with a ``config.py``, its data symlink and its scripts.

    from eegqc import build_report, validate_recording
    from config import DATASET            # when run from a project directory

    qc = validate_recording(DATASET, "P05")
    build_report(DATASET, "P05")
"""

from .dataset import Dataset, MarkerProfile, Protocol
from .projects import discover, load_dataset
from .readers import (
    MARKER_READERS,
    eeg_channels,
    read_easy_markers,
    read_edf_markers,
    read_image_mapping,
    read_impedances,
    read_info_channels,
    read_raw_edf,
    read_raw_nedf,
    read_xdf_markers,
)
from .report import build_report, build_reports
from .trigger_qc import (
    SOURCE_PREFERENCE,
    FormatReport,
    RecordingReport,
    score,
    validate_recording,
)

__all__ = [
    "MARKER_READERS",
    "SOURCE_PREFERENCE",
    "Dataset",
    "FormatReport",
    "MarkerProfile",
    "Protocol",
    "RecordingReport",
    "build_report",
    "build_reports",
    "discover",
    "eeg_channels",
    "load_dataset",
    "read_easy_markers",
    "read_edf_markers",
    "read_image_mapping",
    "read_impedances",
    "read_info_channels",
    "read_raw_edf",
    "read_raw_nedf",
    "read_xdf_markers",
    "score",
    "validate_recording",
]
