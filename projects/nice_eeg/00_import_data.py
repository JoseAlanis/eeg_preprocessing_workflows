"""Import the NICE-EEG recordings and write a QC report per subject.

The dataset is described in ``config.py``; the machinery lives in the ``eegqc``
package. Run from anywhere::

    uv run python projects/nice_eeg/00_import_data.py            # all subjects
    uv run python projects/nice_eeg/00_import_data.py P04 P05

Each subject gets ``projects/nice_eeg/reports/<subject>_qc.html`` for manual
validation: session facts, the trigger verdict per export, channel order,
impedances, PSD, the event timeline and a raw excerpt.

To step through a single recording interactively, use ``explore_subject.py``.
"""

import sys
from pathlib import Path

import mne

# Running this file already puts its directory on sys.path; the insert keeps
# ``config`` importable when the script is invoked from another directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import DATASET  # noqa: E402

from eegqc import build_reports  # noqa: E402

mne.set_log_level("WARNING")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    return 1 if build_reports(DATASET, argv or None) else 0


if __name__ == "__main__":
    sys.exit(main())
