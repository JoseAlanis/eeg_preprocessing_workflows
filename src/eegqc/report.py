"""Per-subject HTML QC report, for eyeballing a recording before preprocessing.

Builds an :class:`mne.Report` covering the things worth checking by hand: session
facts, the trigger verdict per export, the channel order, electrode impedances,
the PSD, the event timeline and a raw excerpt. Everything dataset-specific comes
from the :class:`~eegqc.dataset.Dataset`, so the same report works for any study.

    from eegqc import build_report
    from config import DATASET

    build_report(DATASET, "P04")        # -> <project>/reports/P04_qc.html

Or for a whole project directory::

    python -m eegqc.report projects/nice_eeg
    python -m eegqc.report projects/nice_eeg P04 P05
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless: figures are saved into the report, never shown

import matplotlib.pyplot as plt
import mne
import numpy as np

from . import readers
from .trigger_qc import validate_recording

PSD_FMIN = 1.0
RAW_SEGMENT_S = 20.0    # length of the raw-traces excerpt


def _table(rows, header=None, caption=None) -> str:
    """Minimal HTML table; MNE's report CSS styles it."""
    html = ["<table class='table table-hover table-striped table-sm'>"]
    if caption:
        html.append(f"<caption>{caption}</caption>")
    if header:
        html.append("<tr>" + "".join(f"<th>{c}</th>" for c in header) + "</tr>")
    for row in rows:
        html.append("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>")
    html.append("</table>")
    return "\n".join(html)


def _session_facts(dataset, subject, raw, exports, qc) -> str:
    n_eeg = sum(k == "eeg" for k in raw.get_channel_types())
    rate = f"{raw.info['sfreq']:g} Hz nominal"
    if dataset.effective_sfreq:
        rate += f" (~{dataset.effective_sfreq:.3f} Hz effective)"
    filtering = ("none on-line -- "
                 f"{dataset.line_freq:g} Hz mains present, notch before looking "
                 f"above {dataset.line_freq - 5:g} Hz"
                 if dataset.line_freq else "filtered on-line")
    rows = [
        ("dataset", dataset.name),
        ("subject", subject),
        ("recorded", f"{raw.info['meas_date']:%Y-%m-%d %H:%M}"
                     if raw.info["meas_date"] else "unknown"),
        ("duration", f"{raw.times[-1] / 60:.1f} min ({raw.n_times} samples)"),
        ("sampling rate", rate),
        ("channels", f"{raw.info['nchan']} = {n_eeg} EEG"
                     + (f" + {len(dataset.misc_names)} misc"
                        if dataset.misc_names else "")),
        ("passband as read", f"{raw.info['highpass']:g}-{raw.info['lowpass']:g} Hz"),
        ("on-line filtering", filtering),
        ("signal read from", f"<code>{exports[dataset.signal_format].name}</code>"),
        ("markers read from", f"<b>{qc.best_source or 'NONE'}</b>"),
    ]
    html = _table(rows, caption="Session facts")
    if dataset.notes:
        html += ("<p><b>Dataset caveats</b></p><ul>"
                 + "".join(f"<li>{note}</li>" for note in dataset.notes)
                 + "</ul>")
    return html


def _trigger_table(dataset, qc) -> str:
    # One column per category the protocol requires, whatever those are.
    required = dict(dataset.markers.required())
    rows = []
    for fmt, rep in qc.formats.items():
        colour = "green" if rep.ok else "crimson"
        rows.append((
            fmt,
            f"<b style='color:{colour}'>{rep.verdict}</b>",
            rep.n_total,
            *(f"{rep.counts.get(cat, 0)}/{want}" for cat, want in required.items()),
            rep.n_garbled or "-",
            "; ".join(rep.flags) or "-",
        ))
    blanks = ("-",) * len(required)
    for fmt, err in qc.errors.items():
        rows.append((fmt, "<b style='color:crimson'>ERROR</b>", "-",
                     *blanks, "-", err))
    header = ("export", "verdict", "markers", *required, "garbled", "flags")
    caption = (f"Trigger QC - events taken from "
               f"<b>{qc.best_source or 'NONE'}</b>. Formats are scored "
               f"independently, so a session is classified by measurement rather "
               f"than by a fixed table.")
    return _table(rows, header=header, caption=caption)


def _marker_breakdown(dataset, values) -> str:
    profile = dataset.markers
    counts = (profile.counts(values) if hasattr(profile, "counts")
              else {c: sum(dataset.categorise(v) == c for v in values)
                    for c in profile.categories})
    reference = (profile.reference_counts() if hasattr(profile, "reference_counts")
                 else profile.required())
    rows = []
    for name in profile.categories:
        if name not in counts:
            continue
        want = reference.get(name)
        note = "" if want is None else (
            " &#10003;" if counts[name] == want else f" (expected {want})")
        rows.append((name, f"{counts[name]}{note}"))
    return _table(rows, header=("category", "count"),
                  caption="Markers by category (all trigger codes collapsed)")


def _channel_order_table(dataset, subject, raw, exports) -> str:
    """Channel order three ways, so a mismatch is visible rather than fatal."""
    header = (readers.read_info_channels(exports["info"])
              if "info" in exports else [])
    loaded = dataset.eeg_channels(raw)
    expected_all = list(dataset.ch_names)
    impedances, _ = dataset.read_impedances(subject)

    positions = {}
    for ch in raw.info["chs"]:
        loc = np.asarray(ch["loc"][:3], float)
        positions[ch["ch_name"]] = None if np.all(np.isnan(loc) | (loc == 0)) else loc

    n = max(len(header), len(loaded), len(expected_all))
    rows, mismatches = [], 0
    for i in range(n):
        info_ch = header[i] if i < len(header) else "-"
        file_ch = loaded[i] if i < len(loaded) else "-"
        expected = expected_all[i] if i < len(expected_all) else "-"
        candidates = [c for c in (info_ch, file_ch, expected) if c != "-"]
        agree = len(set(candidates)) == 1
        mismatches += not agree
        rows.append((
            i + 1,
            info_ch,
            file_ch,
            expected,
            "&#10003;" if agree else "<b style='color:crimson'>MISMATCH</b>",
            "yes" if positions.get(file_ch) is not None
            else "<b style='color:crimson'>no</b>",
            f"{impedances[file_ch] / 1000:.1f}"
            if impedances and file_ch in impedances else "-",
        ))

    misc = [ch for ch, kind in zip(raw.ch_names, raw.get_channel_types())
            if kind != "eeg"]
    verdict = ("<b style='color:green'>All orders agree.</b>" if not mismatches
               else f"<b style='color:crimson'>{mismatches} position(s) disagree - "
                    f"do not trust channel-wise results until this is resolved.</b>")
    caption = (
        f"{verdict} This is the amplifier's channel order, which is generally not "
        f"spatially sorted. Column N of the <code>.easy</code> file and value N of "
        f"the <code>ImpVal</code> files follow the same order, so it is what you "
        f"index by when reading those directly. "
        f"Non-EEG channels: {', '.join(misc) or 'none'}."
    )
    head = ("#", ".info header", f"{dataset.signal_format} order",
            "dataset.ch_names", "agree", "has position", "impedance (kOhm)")
    return _table(rows, header=head, caption=caption)


def _sensors_figure(dataset, raw):
    fig = raw.copy().pick("eeg").plot_sensors(show_names=True, show=False)
    fig.set_size_inches(6.5, 6.5)
    fig.suptitle(f"Sensor positions ({dataset.montage})")
    caption = (f"Positions come from MNE's <code>{dataset.montage}</code> montage, "
               f"matched by label -- template coordinates, not digitised for this "
               f"participant.")
    return fig, caption


def _impedance_figure(dataset, subject, raw):
    impedances, source = dataset.read_impedances(subject)
    if impedances is None:
        return None, None
    names = list(dataset.ch_names)
    values = np.array([impedances[ch] for ch in names]) / 1000.0  # kOhm
    good, ok = dataset.impedance_good / 1000, dataset.impedance_ok / 1000
    colours = ["tab:green" if v <= good else "tab:orange" if v <= ok else "tab:red"
               for v in values]

    fig, (bar, topo) = plt.subplots(
        1, 2, figsize=(15, 4.5), gridspec_kw=dict(width_ratios=[2.2, 1])
    )
    bar.bar(names, values, color=colours)
    bar.axhline(good, color="tab:green", ls="--", lw=1, label=f"{good:g} kOhm")
    bar.axhline(ok, color="tab:red", ls="--", lw=1, label=f"{ok:g} kOhm")
    bar.set(ylabel="impedance (kOhm)", title=f"per channel ({source})")
    bar.tick_params(axis="x", rotation=90, labelsize=7)
    bar.legend(fontsize=8)

    mne.viz.plot_topomap(values, raw.copy().pick("eeg").info, axes=topo,
                         show=False, cmap="RdYlGn_r", contours=0, sensors=True)
    topo.set_title("impedance (kOhm)")
    fig.suptitle(f"{subject}: electrode impedances "
                 f"(median {np.median(values):.1f} kOhm, max {values.max():.1f})")
    fig.tight_layout()

    worst = sorted(zip(names, values), key=lambda kv: -kv[1])[:5]
    caption = (f"From <code>{source}</code> (the last usable measurement before "
               f"the recording). Green &le; {good:g} kOhm, orange &le; {ok:g} kOhm, "
               f"red above. Highest: "
               + ", ".join(f"{ch} {v:.1f}" for ch, v in worst) + " kOhm.")
    return fig, caption


def _psd_figure(dataset, raw_eeg):
    """PSD past the second mains harmonic, so line noise is unmistakable."""
    nyquist = raw_eeg.info["sfreq"] / 2
    fmax = min(2.4 * dataset.line_freq if dataset.line_freq else 120.0, nyquist - 1)
    spectrum = raw_eeg.compute_psd(method="welch", fmin=PSD_FMIN, fmax=fmax,
                                   n_fft=int(4 * raw_eeg.info["sfreq"]),
                                   verbose=False)
    fig = spectrum.plot(spatial_colors=True, show=False, amplitude=False)
    caption = "PSD (Welch), no reference or filtering applied."
    if dataset.line_freq:
        for harmonic in (dataset.line_freq, 2 * dataset.line_freq):
            if harmonic < fmax:
                fig.axes[0].axvline(harmonic, color="crimson", ls=":", lw=1)
        caption = (f"Dotted red lines mark {dataset.line_freq:g} Hz and its "
                   f"harmonic. Notch or low-pass before interpreting anything "
                   f"above {dataset.line_freq - 5:g} Hz.")
    fig.suptitle("PSD (no reference applied)")
    return fig, caption


def _events_figure(dataset, events, event_id, raw):
    fig = mne.viz.plot_events(events, sfreq=raw.info["sfreq"],
                              first_samp=raw.first_samp, event_id=event_id,
                              show=False)
    fig.suptitle("Event timeline")
    caption = ("Codes collapsed into categories. Check the block structure looks "
               "like the protocol: resting first, then the trial sequence.")
    return fig, caption


def _first_trials(dataset, values, onsets, mapping, n=8) -> str:
    rows = []
    for value, onset in zip(np.asarray(values, int), np.asarray(onsets, float)):
        if int(value) in mapping:
            rows.append((len(rows) + 1, int(value), mapping[int(value)],
                         f"{onset:.2f} s"))
        if len(rows) == n:
            break
    return _table(rows, header=("#", "trigger", "stimulus", "onset"),
                  caption=f"First {len(rows)} stimulus trials "
                          f"({len(mapping)} in the stimulus set)")


def build_report(dataset, subject, *, out_dir=None, open_browser=False) -> Path:
    """Build the QC report for one subject and return the written .html path."""
    print(f"[{dataset.name}/{subject}]")
    exports = dataset.find_exports(subject)
    if dataset.signal_format not in exports:
        raise FileNotFoundError(
            f"{subject}: no {dataset.signal_format} export to read the signal from")

    qc = validate_recording(dataset, subject)
    print("   ", qc.summary())

    raw = dataset.read_raw(exports[dataset.signal_format], preload=False)

    report = mne.Report(title=f"{dataset.name} QC - {subject}", verbose=False)
    report.add_html(_session_facts(dataset, subject, raw, exports, qc),
                    title="Session facts", section="Overview")
    report.add_html(_trigger_table(dataset, qc),
                    title="Trigger QC", section="Overview")

    # Reported rather than asserted: a report that tells you the cap order is
    # wrong is more useful than no report at all.
    report.add_html(_channel_order_table(dataset, subject, raw, exports),
                    title="Channel order", section="Channels")
    fig, caption = _sensors_figure(dataset, raw)
    report.add_figure(fig, title="Sensor positions", caption=caption,
                      section="Channels")

    values = onsets = None
    if qc.ok:
        values, onsets = qc.best_markers()
        raw.set_annotations(dataset.as_annotations(values, onsets))
        report.add_html(_marker_breakdown(dataset, values),
                        title="Marker counts", section="Events")
        if mapping := dataset.read_image_mapping(subject):
            report.add_html(_first_trials(dataset, values, onsets, mapping),
                            title="Stimulus identities", section="Events")
        events, event_id = dataset.as_events(values, onsets,
                                             first_samp=raw.first_samp)
        fig, caption = _events_figure(dataset, events, event_id, raw)
        report.add_figure(fig, title="Event timeline", caption=caption,
                          section="Events")
    else:
        report.add_html(
            "<p style='color:crimson'><b>No export carries an intact marker "
            "stream - events could not be attached.</b></p>",
            title="Events unavailable", section="Events")

    fig, caption = _impedance_figure(dataset, subject, raw)
    if fig is not None:
        report.add_figure(fig, title="Impedances", caption=caption,
                          section="Data quality")

    raw_eeg = raw.copy().pick("eeg").load_data(verbose=False)
    fig, caption = _psd_figure(dataset, raw_eeg)
    report.add_figure(fig, title="PSD", caption=caption, section="Data quality")

    # Raw excerpt from the first resting marker, for a look at drift and blinks.
    start = 0.0
    if values is not None:
        rest_codes = {dataset.markers.rest_eyes_open,
                      dataset.markers.rest_eyes_closed} - {None}
        rest = [o for v, o in zip(values, onsets) if int(v) in rest_codes]
        if rest:
            start = float(min(rest))
    excerpt = raw_eeg.copy().crop(start,
                                  min(start + RAW_SEGMENT_S, raw_eeg.times[-1]))
    report.add_raw(excerpt,
                   title=f"Raw traces ({RAW_SEGMENT_S:.0f} s from {start:.0f} s)",
                   psd=False, butterfly=False, tags=("raw", "excerpt"))

    report.add_html(f"<pre>{qc.report()}</pre>", title="QC log", section="Appendix")

    out_dir = Path(out_dir or dataset.report_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{subject}_qc.html"
    report.save(path, overwrite=True, open_browser=open_browser, verbose=False)
    plt.close("all")
    print(f"    wrote {path}")
    return path


def build_reports(dataset, subjects=None, **kwargs) -> list[str]:
    """Build a report per subject; returns the names that failed."""
    requested = list(subjects) if subjects else dataset.subjects()
    print(f"building reports for {dataset.name}: {', '.join(requested)}\n")
    failed = []
    for subject in requested:
        try:
            build_report(dataset, subject, **kwargs)
        except Exception as exc:  # noqa: BLE001 - one bad session must not stop the batch
            print(f"    ! {subject} failed: {type(exc).__name__}: {exc}")
            failed.append(subject)
    if failed:
        print(f"\nfailed: {', '.join(failed)}")
    else:
        print(f"\nall {len(requested)} report(s) written")
    return failed


def _main(argv=None) -> int:
    from .projects import load_dataset

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("project", help="project directory containing config.py")
    parser.add_argument("subjects", nargs="*",
                        help="subject names (default: all of them)")
    parser.add_argument("-o", "--out-dir", default=None, type=Path)
    parser.add_argument("--open", action="store_true",
                        help="open each report in a browser when it is written")
    args = parser.parse_args(argv)

    dataset = load_dataset(args.project)
    failed = build_reports(dataset, args.subjects,
                          out_dir=args.out_dir, open_browser=args.open)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(_main())
