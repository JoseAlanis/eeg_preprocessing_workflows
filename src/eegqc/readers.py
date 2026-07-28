"""File-format readers: Neuroelectrics NIC exports and LSL/XDF.

These handle *formats*, not studies -- any NIC + LabRecorder setup produces them.
Which of them a given study has, and what the markers mean, is described by a
:class:`eegqc.dataset.Dataset`.

    ``.edf``   32 EEG (uV) + accel; NIC writes ``Trigger#<int>`` annotations
    ``.easy``  headerless text, tab-separated: EEG (nV) | accel | trigger | unix-ms
    ``.nedf``  NIC binary; MNE reads it with labelled channels + an ``STI 014``
    ``.xdf``   LSL: EEG stream plus one or two marker streams
    ``.info``  text header: cap order, sampling rate, units, filter settings
    ``ImpVal.txt``  one impedance measurement per file, one value per channel

Every marker reader returns ``(values, onsets_s, n_garbled)``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np


# ---------------------------------------------------------------------------
# signal
# ---------------------------------------------------------------------------
def read_raw_edf(path, *, preload=False, misc=()):
    """Read a NIC EDF export.

    ``encoding="latin1"`` is required because NIC leaves stale bytes in the EDF+
    annotation records, which breaks the default utf-8 decode. Two warnings are
    expected and harmless: a record-count/file-size mismatch (the recording was
    not stopped cleanly) and differing per-channel highpass settings.
    """
    import mne

    return mne.io.read_raw_edf(path, preload=preload, encoding="latin1",
                               misc=list(misc))


def read_raw_nedf(path, *, preload=False):
    """Read a NIC ``.nedf`` export: labelled channels plus an ``STI 014``.

    Needs ``defusedxml``. The stim channel comes off the same hardware trigger
    line as the ``.easy`` column, so it inherits that line's reliability.
    """
    import mne

    return mne.io.read_raw_nedf(path, preload=preload)


def eeg_channels(raw) -> list[str]:
    """The EEG channel names of ``raw``, in file order."""
    return [ch for ch, kind in zip(raw.ch_names, raw.get_channel_types())
            if kind == "eeg"]


def read_info_channels(info_path) -> list[str]:
    """Cap order from a NIC ``.info`` header (``Channel 1: P8`` ...).

    This is the amplifier's channel order, which is generally *not* spatially
    sorted. Column N of the ``.easy`` file and value N of the ``ImpVal`` files
    both follow it.
    """
    return re.findall(r"Channel \d+: (\S+)", Path(info_path).read_text())


# ---------------------------------------------------------------------------
# markers
# ---------------------------------------------------------------------------
def read_xdf_markers(path):
    """Markers from an XDF, in EEG-stream time.

    A NIC + PsychoPy recording carries *two* marker streams with the same
    content: the experiment's own LSL outlet -- what was sent -- and NIC's relay
    (``...-Markers``) -- what the amplifier received over WiFi. We prefer the
    sent stream, since the relay travels the same path that corrupts the hardware
    triggers, and report any disagreement as garbled.
    """
    import pyxdf

    streams, _ = pyxdf.load_xdf(str(path))
    eeg = next(s for s in streams if s["info"]["type"][0] == "EEG")
    t0 = float(eeg["time_stamps"][0])

    def values_onsets(stream):
        return (np.asarray([int(v[0]) for v in stream["time_series"]], int),
                np.asarray(stream["time_stamps"], float) - t0)

    marker_streams = [s for s in streams if s["info"]["type"][0] == "Markers"]
    if not marker_streams:
        raise ValueError("no marker stream in the XDF")
    relay = [s for s in marker_streams if s["info"]["name"][0].endswith("-Markers")]
    sent = [s for s in marker_streams if s not in relay]

    values, onsets = values_onsets(sent[0] if sent else relay[0])
    n_garbled = 0
    if sent and relay:
        relay_values, _ = values_onsets(relay[0])
        if not np.array_equal(values, relay_values):
            n_garbled = abs(len(values) - len(relay_values)) or 1
    return values, onsets, n_garbled


def read_edf_markers(path):
    """Markers from NIC's ``Trigger#<int>`` EDF+ annotations.

    Descriptions that don't match exactly are stale-buffer byte-bleed and are
    counted as garbled rather than parsed.
    """
    annot = read_raw_edf(path, preload=False).annotations
    values, onsets, n_garbled = [], [], 0
    for onset, desc in zip(annot.onset, annot.description):
        if m := re.fullmatch(r"Trigger#(\d+)", str(desc)):
            values.append(int(m.group(1)))
            onsets.append(float(onset))
        else:
            n_garbled += 1
    return np.asarray(values, int), np.asarray(onsets, float), n_garbled


def read_easy_markers(path, *, sfreq, column):
    """Markers from a ``.easy`` trigger column.

    Values are held over consecutive samples, so only the onset of each run is
    kept. This hardware path can be noisy: on some sessions the column carries
    tens of thousands of spurious pulses, which the QC then flags.
    """
    import pandas as pd

    col = pd.read_csv(path, sep="\t", header=None,
                      usecols=[column]).to_numpy().ravel()
    nz = np.flatnonzero(col != 0)
    if nz.size == 0:
        return np.array([], int), np.array([], float), 0
    starts = nz[np.r_[True, np.diff(nz) > 1]]
    return col[starts].astype(int), starts / sfreq, 0


MARKER_READERS = {
    "xdf": read_xdf_markers,
    "edf": read_edf_markers,
    "easy": read_easy_markers,
}


# ---------------------------------------------------------------------------
# extras
# ---------------------------------------------------------------------------
def read_image_mapping(path) -> dict[int, str]:
    """Trigger code -> stimulus category from a PsychoPy image-mapping JSON."""
    mapping = json.loads(Path(path).read_text())
    return {item["trigger"]: item["category"]
            for item in mapping["sampled"].values()}


def read_impedances(directory, ch_names):
    """(channel->ohms, source filename) from the last usable ImpVal measurement.

    NIC writes one file per measurement, timestamped in the filename; the last
    one before the recording is the state the data were acquired in. Files where
    every value is negative are failed measurements and are skipped.
    """
    files = sorted(Path(directory).glob("*_ImpVal.txt"))
    for path in reversed(files):
        values = np.fromstring(path.read_text().strip(), sep="\t")
        if values.size == len(ch_names) and not np.all(values < 0):
            return dict(zip(ch_names, values)), path.name
    return None, None
