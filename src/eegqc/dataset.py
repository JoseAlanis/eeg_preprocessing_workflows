"""Dataset description -- everything project-specific, in one object.

A :class:`Dataset` says where the recordings are, what the cap looks like and
what the trigger stream should contain. The QC and report code is written against
this interface only, so pointing the machinery at another study means writing one
of these, not editing the library.

See ``projects/nice_eeg/config.py`` for a worked example.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol as RuntimeProtocol
from typing import runtime_checkable

import numpy as np

from . import readers


@runtime_checkable
class Protocol(RuntimeProtocol):
    """What the QC needs to know about a study's trigger stream.

    :class:`MarkerProfile` implements this for the common "stimulus onsets plus an
    optional recall block" shape. A study shaped differently -- an oddball with
    standard/deviant counts, a resting-only recording, a design with per-block
    quotas -- supplies its own object with these four members in its
    ``config.py``, without touching the library:

    ``categorise(value)``
        one trigger value -> a category name.
    ``categories``
        every category name -> MNE event id, in display order.
    ``required()``
        category -> how many a complete run must have. Drives PASS/FAIL.
    ``check(values, n_garbled)``
        the whole marker stream -> a list of human-readable problems. Empty
        means intact. ``MarkerProfile.check`` is a reasonable model: compare
        against ``required()``, then flag corruption and implausible totals.
    """

    @property
    def categories(self) -> dict[str, int]: ...
    def categorise(self, value: int) -> str: ...
    def required(self) -> dict[str, int]: ...
    def check(self, values, n_garbled: int) -> list[str]: ...


@dataclass(frozen=True)
class MarkerProfile:
    """A run of stimulus onsets, optionally with a recall block and rest markers.

    ``image_range``/``recall_range`` are inclusive code ranges; the expected
    counts are what a full run sends. ``max_plausible`` guards the opposite
    failure from dropped markers: a trigger line firing thousands of spurious
    pulses can otherwise clear the "enough onsets" bar while being meaningless.

    Implements :class:`Protocol`. If your experiment doesn't fit this shape, write
    your own instead of bending these fields -- see ``projects/README.md``.
    """

    image_range: tuple[int, int]
    recall_range: tuple[int, int] | None = None
    expected_n_image: int = 0
    expected_n_recall: int = 0
    image_offset: int | None = None
    rest_eyes_open: int | None = None
    rest_eyes_closed: int | None = None
    max_plausible: int = 2_000

    def categorise(self, value: int) -> str:
        """Collapse one trigger value into a human-readable category."""
        value = int(value)
        if self.rest_eyes_open is not None and value == self.rest_eyes_open:
            return "rest/eyes-open"
        if self.rest_eyes_closed is not None and value == self.rest_eyes_closed:
            return "rest/eyes-closed"
        if self.image_range[0] <= value <= self.image_range[1]:
            return "image onset"
        if self.image_offset is not None and value == self.image_offset:
            return "image offset"
        if self.recall_range and self.recall_range[0] <= value <= self.recall_range[1]:
            return "recall"
        return "other"

    @property
    def categories(self) -> dict[str, int]:
        """Category name -> MNE event id."""
        names = ["rest/eyes-open", "rest/eyes-closed", "image onset",
                 "image offset", "recall", "other"]
        return {name: i for i, name in enumerate(names, start=1)}

    def counts(self, values) -> dict[str, int]:
        """Category -> how many markers of it are present."""
        found: dict[str, int] = {}
        for value in np.asarray(values, int):
            category = self.categorise(value)
            found[category] = found.get(category, 0) + 1
        return found

    def required(self) -> dict[str, int]:
        """Category -> count a complete run must have. Drives PASS/FAIL.

        Stimulus offsets are deliberately excluded: they are informational (see
        :meth:`reference_counts`), and a missing offset marker does not make the
        onsets unusable.
        """
        return {name: count for name, count in
                (("image onset", self.expected_n_image),
                 ("recall", self.expected_n_recall)) if count}

    def reference_counts(self) -> dict[str, int]:
        """Counts worth *showing* next to the observed ones, including offsets."""
        reference = dict(self.required())
        if self.image_offset is not None and self.expected_n_image:
            reference["image offset"] = self.expected_n_image
        return reference

    def check(self, values, n_garbled: int) -> list[str]:
        """Everything wrong with this marker stream; empty means intact."""
        found = self.counts(values)
        flags = []
        for category, want in self.required().items():
            got = found.get(category, 0)
            if got < want:
                flags.append(f"{category} {got}/{want}")
            elif got > want:
                flags.append(f"{category} {got} > expected {want}")
        if n_garbled:
            flags.append(f"{n_garbled} garbled annotation(s)")
        if len(values) > self.max_plausible:
            flags.append(f"{len(values)} markers -- spurious pulses")
        return flags


@dataclass(frozen=True)
class Dataset:
    """One study's worth of recordings.

    Only ``name``, ``root``, ``ch_names``, ``globs`` and ``markers`` have no
    sensible default. ``root`` and ``report_dir`` are best given as absolute
    paths (e.g. built from ``Path(__file__).parent``) so scripts work from any
    working directory.
    """

    name: str
    root: Path
    ch_names: Sequence[str]
    globs: Mapping[str, str]
    markers: MarkerProfile

    #: Directory names to treat as subjects. The default takes everything.
    subject_glob: str = "*"
    #: Nominal sampling rate; ``effective_sfreq`` is only used for display.
    sfreq: float = 500.0
    effective_sfreq: float | None = None
    #: Non-EEG channels present in the signal file (accelerometer etc.).
    misc_names: Sequence[str] = ()
    montage: str = "standard_1020"
    #: Mains frequency, or None if the recording was filtered on-line.
    line_freq: float | None = 50.0
    #: Which export the *signal* is read from, and which carry triggers.
    signal_format: str = "edf"
    trigger_formats: Sequence[str] = ("xdf", "edf", "easy")
    #: 0-based trigger column in a headerless Neuroelectrics ``.easy`` file.
    easy_trigger_col: int = 35
    impedance_good: float = 10_000.0
    impedance_ok: float = 20_000.0
    report_dir: Path = Path("reports")
    #: Environment variable that overrides ``root`` when set.
    env_var: str | None = None
    #: Free-text caveats rendered near the top of every report.
    notes: Sequence[str] = field(default_factory=tuple)

    # -- locations ---------------------------------------------------------
    def data_root(self) -> Path:
        """Where the recordings are, honouring :attr:`env_var` if set."""
        if self.env_var and (override := os.environ.get(self.env_var)):
            return Path(override)
        return Path(self.root)

    def subjects(self) -> list[str]:
        root = self.data_root()
        if not root.is_dir():
            raise FileNotFoundError(
                f"{self.name}: no data at {root}"
                + (f" (set ${self.env_var} to override)" if self.env_var else "")
            )
        return sorted(p.name for p in root.glob(self.subject_glob) if p.is_dir())

    def subject_dir(self, subject: str) -> Path:
        path = self.data_root() / subject
        if not path.is_dir():
            raise FileNotFoundError(f"no such subject directory: {path}")
        return path

    def find_exports(self, subject: str) -> dict[str, Path]:
        """Locate each export for one subject. Missing formats are absent."""
        directory = self.subject_dir(subject)
        found = {}
        for fmt, pattern in self.globs.items():
            if matches := sorted(directory.glob(pattern)):
                found[fmt] = matches[0]
        return found

    # -- signal ------------------------------------------------------------
    def read_raw(self, subject_or_path, *, preload=False, montage=True):
        """Read the signal export as an MNE ``Raw``, montage applied."""
        path = (subject_or_path if isinstance(subject_or_path, (str, Path))
                and Path(subject_or_path).exists()
                else self.find_exports(str(subject_or_path))[self.signal_format])
        raw = readers.read_raw_edf(path, preload=preload,
                                   misc=list(self.misc_names))
        if montage and self.montage:
            raw.set_montage(self.montage, match_case=False, on_missing="warn")
        return raw

    def eeg_channels(self, raw) -> list[str]:
        return readers.eeg_channels(raw)

    def check_channel_order(self, raw, info_path=None) -> None:
        """Raise if the loaded channel order disagrees with :attr:`ch_names`."""
        if info_path is not None:
            header = readers.read_info_channels(info_path)
            if header != list(self.ch_names):
                raise AssertionError(f"cap order differs from {Path(info_path).name}")
        if readers.eeg_channels(raw) != list(self.ch_names):
            raise AssertionError("loaded EEG channel order differs from ch_names")

    # -- markers -----------------------------------------------------------
    def read_markers(self, subject: str, fmt: str):
        """(values, onsets_s, n_garbled) for one subject/format."""
        path = self.find_exports(subject)[fmt]
        reader = readers.MARKER_READERS[fmt]
        if fmt == "easy":
            return reader(path, sfreq=self.sfreq, column=self.easy_trigger_col)
        return reader(path)

    def categorise(self, value: int) -> str:
        return self.markers.categorise(value)

    def as_events(self, values, onsets, *, first_samp=0):
        """(events, event_id) in MNE form, codes collapsed by category."""
        labels = [self.markers.categorise(v) for v in values]
        categories = self.markers.categories
        used = {name: code for name, code in categories.items() if name in labels}
        events = np.column_stack([
            (np.asarray(onsets, float) * self.sfreq).round().astype(int) + first_samp,
            np.zeros(len(values), int),
            [categories[label] for label in labels],
        ])
        return events, used

    def as_annotations(self, values, onsets):
        """Raw trigger values as MNE annotations (descriptions are the codes)."""
        import mne

        return mne.Annotations(np.asarray(onsets, float),
                               np.zeros(len(onsets)),
                               [str(int(v)) for v in values])

    # -- extras ------------------------------------------------------------
    def read_impedances(self, subject: str):
        """(channel->ohms, source filename) from the last usable measurement."""
        return readers.read_impedances(self.subject_dir(subject), self.ch_names)

    def read_image_mapping(self, subject: str) -> dict[int, str]:
        """Trigger code -> stimulus label, or {} if this dataset has no mapping."""
        exports = self.find_exports(subject)
        if "mapping" not in exports:
            return {}
        return readers.read_image_mapping(exports["mapping"])
