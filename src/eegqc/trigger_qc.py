"""Trigger-integrity QC: score every export, don't trust any one of them.

A session is often exported in several formats that should carry the *same*
markers -- the experiment's own LSL stream (what was sent) and one or more
amplifier exports of the hardware trigger line (what was captured). In practice
they disagree, in at least four ways:

* **incomplete** -- the hardware path dropped onsets;
* **garbled**    -- stale buffer bytes turn some annotations into junk;
* **spurious**   -- a trigger column fires far more pulses than the run sent, so
  a "complete" count can still be meaningless;
* **truncated**  -- the recorder stopped early, leaving a stub with neither the
  markers nor the signal.

So every available export is scored against the dataset's
:class:`~eegqc.dataset.MarkerProfile` and the best source is chosen *by
measurement*. A new session is classified without anyone editing a table.

The scoring was adapted from an earlier, project-specific pipeline whose
per-session verdicts had been validated by hand; this version reproduces them
while deriving the choice from the files.

    from eegqc import validate_recording
    from config import DATASET

    qc = validate_recording(DATASET, "P05")
    print(qc.report(), qc.best_source)
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field

import numpy as np

#: Preference order among formats whose triggers are equally intact. The sent
#: stream wins: the hardware path is the one with a track record of dropping
#: markers. Formats absent from a dataset are skipped.
SOURCE_PREFERENCE = ("xdf", "edf", "easy", "nedf")


@dataclass
class FormatReport:
    """How one export's markers scored against the study's protocol.

    ``counts`` and ``required`` are keyed by protocol category, so this type
    carries no assumption about what a run consists of.
    """

    name: str
    n_total: int
    counts: dict[str, int]
    required: dict[str, int]
    n_garbled: int
    flags: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.flags

    @property
    def verdict(self) -> str:
        return "PASS" if self.ok else "FAIL"

    def line(self) -> str:
        got = ", ".join(f"{self.counts.get(cat, 0)}/{want} {cat}"
                        for cat, want in self.required.items())
        detail = f"{got} of {self.n_total} markers" if got \
            else f"{self.n_total} markers"
        if self.n_garbled:
            detail += f", {self.n_garbled} garbled"
        return (f"{self.name:4s} {self.verdict}  ({detail})"
                + (f"  [{'; '.join(self.flags)}]" if self.flags else ""))


def score(name, values, n_garbled, protocol) -> FormatReport:
    """Score one export's markers, delegating every judgement to ``protocol``.

    The protocol decides what the categories are, how many of each a complete run
    needs, and what counts as broken -- see :class:`eegqc.dataset.Protocol`.
    """
    return FormatReport(
        name=name,
        n_total=int(len(np.asarray(values))),
        counts=protocol.counts(values) if hasattr(protocol, "counts")
        else _counts_via_categorise(protocol, values),
        required=dict(protocol.required()),
        n_garbled=n_garbled,
        flags=list(protocol.check(values, n_garbled)),
    )


def _counts_via_categorise(protocol, values) -> dict[str, int]:
    """Fallback for a protocol that implements ``categorise`` but not ``counts``."""
    found: dict[str, int] = {}
    for value in np.asarray(values, int):
        category = protocol.categorise(value)
        found[category] = found.get(category, 0) + 1
    return found


@dataclass
class RecordingReport:
    """Per-format verdicts for one session, plus the chosen marker source."""

    subject: str
    profile: object
    formats: dict[str, FormatReport]
    errors: dict[str, str] = field(default_factory=dict)
    markers: dict[str, tuple] = field(default_factory=dict, repr=False)

    @property
    def usable(self) -> list[str]:
        """Formats whose triggers are complete and clean, in preference order."""
        ranked = [f for f in SOURCE_PREFERENCE if f in self.formats]
        ranked += [f for f in self.formats if f not in SOURCE_PREFERENCE]
        return [f for f in ranked if self.formats[f].ok]

    @property
    def corrupted(self) -> list[str]:
        """Incomplete/garbled/spurious formats, plus unreadable ones."""
        return ([n for n, r in self.formats.items() if not r.ok]
                + list(self.errors))

    @property
    def ok(self) -> bool:
        """True if at least one export carries the full marker stream."""
        return bool(self.usable)

    @property
    def best_source(self) -> str | None:
        """The format events should be taken from, or None if none is intact."""
        return self.usable[0] if self.usable else None

    def best_markers(self):
        """(values, onsets_s) from :attr:`best_source`."""
        if self.best_source is None:
            raise RuntimeError(f"{self.subject}: no usable trigger source")
        values, onsets, _ = self.markers[self.best_source]
        return values, onsets

    def summary(self) -> str:
        head = f"[trigger-qc] {self.subject}: "
        if not self.formats and self.errors:
            return head + "no readable exports (" + \
                "; ".join(f"{k}: {v}" for k, v in self.errors.items()) + ")"
        if not self.corrupted:
            return head + f"all triggers OK ({', '.join(self.usable)})"
        why = {n: "; ".join(r.flags) for n, r in self.formats.items() if not r.ok}
        why.update(self.errors)
        bad = ", ".join(f"{n} ({why[n]})" for n in self.corrupted)
        tail = f"use {self.best_source}" if self.ok else "NO USABLE TRIGGERS"
        return head + "corrupted: " + bad + " -> " + tail

    def report(self) -> str:
        expect = ", ".join(f"{count} {name}"
                           for name, count in self.profile.required().items())
        lines = [f"=== trigger QC: {self.subject}"
                 + (f" (expect {expect}) ===" if expect else " ===")]
        lines += ["  " + r.line() for r in self.formats.values()]
        lines += [f"  {fmt:4s} ERROR  ({err})" for fmt, err in self.errors.items()]
        lines.append("  marker source: " + (self.best_source
                                            or "NONE -- triggers compromised!"))
        return "\n".join(lines)


def validate_recording(dataset, subject, *, formats=None) -> RecordingReport:
    """Validate the triggers of one session of ``dataset``.

    Reads every available trigger-bearing export, scores each, and keeps the
    parsed markers so callers don't pay to read them twice. ``report.ok`` is True
    iff at least one export has the complete marker stream; use
    ``report.best_source`` / ``report.best_markers()`` for the events.
    """
    exports = dataset.find_exports(subject)
    profile = dataset.markers
    reports: dict[str, FormatReport] = {}
    errors: dict[str, str] = {}
    markers: dict[str, tuple] = {}

    for fmt in formats or dataset.trigger_formats:
        if fmt not in exports:
            continue
        try:
            values, onsets, n_garbled = dataset.read_markers(subject, fmt)
        except Exception as exc:  # noqa: BLE001 - report, don't crash the batch
            errors[fmt] = f"{type(exc).__name__}: {exc}"
            continue
        markers[fmt] = (values, onsets, n_garbled)
        reports[fmt] = score(fmt, values, n_garbled, profile)

    return RecordingReport(subject, profile, reports, errors, markers)


def _main(argv=None) -> int:
    """CLI for a project directory: ``python -m eegqc.trigger_qc <project>``."""
    from .projects import load_dataset

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("project", help="project directory containing config.py")
    parser.add_argument("subjects", nargs="*",
                        help="subject names (default: all of them)")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="print the full per-format table, not just one line")
    args = parser.parse_args(argv)

    dataset = load_dataset(args.project)
    all_ok = True
    for subject in args.subjects or dataset.subjects():
        qc = validate_recording(dataset, subject)
        print(qc.report() if args.verbose else qc.summary())
        all_ok &= qc.ok
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(_main())
