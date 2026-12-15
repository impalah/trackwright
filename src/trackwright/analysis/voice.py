"""Voice diagnostics (TW-1623): what a voice recording suffers from, each finding with a confidence.

Pure analyses of one voice track's export, read once in blocks (an hour of voice never sits in memory), with
the speech regions from :mod:`trackwright.analysis.speech` (file seconds). Nothing is treated here: the
findings say what was measured, how sure the measure is, and where to listen.

- **spectrum:** the long-term average spectrum of the speech, in six bands, relative to the whole and (TW-1624)
  as absolute levels, so a before and after can be compared band by band;
- **hum:** peaks at 50 or 60 Hz and their harmonics in the pauses, against the spectrum around each, and each
  harmonic's own level (a 30 dB peak over near silence can still be inaudible);
- **noise:** the signal-to-noise ratio (typical speech level against the floor of the pauses) and its colour;
- **plosives:** bursts below 80 Hz that dominate a 10 ms window inside speech (a voice's fundamental is above
  80 Hz, a "p" or "b" hitting the microphone is not);
- **clicks:** short transients above 3 kHz standing far above their surroundings, near speech;
- **sibilance:** windows where the 5-10 kHz band is as loud as typical speech, and how loud its peaks are (a
  de-esser lowers the peaks without always taking them under the threshold);
- **reverb:** how fast the level falls after a phrase ends (followed by a pause), as a T60 estimate.

The thresholds are starting values, chosen on synthetic signals and checked on a real episode (TW-1623);
they are not standards. The confidence says how much the data supports each finding.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import numpy.typing as npt
from scipy import signal

from trackwright.analysis.frames import iter_blocks, probe

Array = npt.NDArray[np.float64]
Span = tuple[float, float]
Severity = Literal["none", "mild", "moderate", "strong"]

BIN = 0.01  # seconds: every envelope is kept in bins of about 10 ms (exactly round(rate * BIN) samples)
LTAS_FRAME = 4096
HUM_FRAME = 32768  # 1.46 Hz at 48 kHz (50 and 60 Hz apart); 0.68 s, so pauses of 1 s count
BLOCK_SECONDS = 30.0
EPS = 1e-20
BANDS: tuple[tuple[str, float, float], ...] = (
    ("rumble", 20, 80),
    ("low", 80, 250),
    ("body", 250, 1000),
    ("presence", 1000, 4000),
    ("sibilance", 4000, 10000),
    ("air", 10000, 20000),
)
MAX_TIMES = 20
CLICK_AUDIBLE_DB = -30.0  # a click's peak no more than 30 dB under the typical speech level
CLICK_CREST = 30.0  # over its surroundings (+-40 ms); TW-1623: x10 caught a presenter's ordinary speech
CLICK_OWN_CREST = 12.0  # within its 10 ms: a click is 1-2 ms, a consonant fills the window


@dataclass(slots=True)
class Finding:
    problem: str
    detected: bool
    severity: Severity
    confidence: float
    """0..1: how much the data supports the finding (not how bad it is)."""
    measures: dict[str, float | str | None] = field(default_factory=dict)
    times: list[float] = field(default_factory=list)
    """Where to listen (file seconds), the strongest first."""
    note: str = ""


@dataclass(slots=True)
class VoiceDiagnosis:
    seconds: float
    rate: int
    speech_seconds: float
    findings: list[Finding]


def _band_dbfs(power: Array, frame: int) -> float:
    """RMS level (dBFS: 10 log10 of the mean square, a full-scale sine is -3) of the bins in ``power``, a
    one-sided Hann-windowed power spectrum of ``frame`` samples (Parseval with the window's energy)."""
    window = np.hanning(frame)
    return round(_db(2 * float(power.sum()) / (frame * float((window * window).sum()))), 1)


def _db(power: float) -> float:
    return float(10 * np.log10(max(power, EPS)))


class _Frames:
    """Cuts a stream of chunks into frames of ``size`` samples, keeping each frame's index."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.pending = np.zeros(0)
        self.index = 0

    def feed(self, chunk: Array) -> Iterator[tuple[int, Array]]:
        data = np.concatenate([self.pending, chunk])
        whole = len(data) // self.size
        for i in range(whole):
            yield self.index + i, data[i * self.size : (i + 1) * self.size]
        self.index += whole
        self.pending = data[whole * self.size :]

    def bins(self, chunk: Array) -> Array:
        """The frames of ``chunk`` as rows (no per-frame Python loop: used for the 10 ms envelopes)."""
        data = np.concatenate([self.pending, chunk])
        whole = len(data) // self.size
        self.index += whole
        self.pending = data[whole * self.size :]
        return data[: whole * self.size].reshape(whole, self.size)


class _Band:
    """A band-pass (or high/low-pass) filter that keeps its state between blocks."""

    @staticmethod
    def fits(rate: int, low: float | None) -> bool:
        """TW-1715 (A-09): a band starting at or above Nyquist does not exist at ``rate`` (8 kHz has no 5 kHz)."""
        return low is None or low < 0.99 * rate / 2

    def __init__(self, rate: int, low: float | None, high: float | None) -> None:
        nyquist = rate / 2
        if low is not None and high is not None:
            self.sos = signal.butter(4, [low / nyquist, min(high, 0.99 * nyquist) / nyquist], "bandpass", output="sos")
        elif low is not None:
            self.sos = signal.butter(4, low / nyquist, "highpass", output="sos")
        else:
            assert high is not None
            self.sos = signal.butter(4, high / nyquist, "lowpass", output="sos")
        self.zi = np.zeros((self.sos.shape[0], 2))

    def __call__(self, x: Array) -> Array:
        y, self.zi = signal.sosfilt(self.sos, x, zi=self.zi)
        return np.asarray(y, dtype=np.float64)


def _mask(regions: Sequence[Span], count: int, step: float, pad: float = 0.0) -> npt.NDArray[np.bool_]:
    """True for every step (of ``step`` seconds) inside a region widened by ``pad``."""
    mask = np.zeros(count, dtype=bool)
    for a, b in regions:
        mask[max(0, int((a - pad) / step)) : min(count, int(np.ceil((b + pad) / step)))] = True
    return mask


@dataclass(slots=True)
class _Envelopes:
    total: list[Array] = field(default_factory=list)
    lf: list[Array] = field(default_factory=list)
    mid: list[Array] = field(default_factory=list)
    sib: list[Array] = field(default_factory=list)
    hp_peak: list[Array] = field(default_factory=list)
    hp_rms: list[Array] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Pass:
    """What one pass over the file gives."""

    envelopes: dict[str, Array]
    speech_spectrum: Array
    hum_spectrum: Array
    rate: int
    pause_frames: int
    seconds: float
    step: float
    """The exact length of an envelope bin: ``round(rate * BIN) / rate`` (TW-1715, A-03)."""
    missing: tuple[str, ...]
    """Bands above the file's Nyquist frequency, not measurable (A-09)."""


BAND_EDGES: dict[str, tuple[float, float | None]] = {
    "lf": (20, 80),
    "mid": (1000, 4000),
    "sib": (5000, 10000),
    "hp": (3000, None),
}


def _read(path: Path, regions: Sequence[Span]) -> _Pass:
    """One pass over the file: the envelopes in bins of about 10 ms, the speech spectrum and the pause spectrum."""
    info = probe(path)
    rate = info.rate
    bin_size = round(rate * BIN)
    bands = {name: _Band(rate, low, high) for name, (low, high) in BAND_EDGES.items() if _Band.fits(rate, low)}
    missing = tuple(name for name in BAND_EDGES if name not in bands)
    cutters = {name: _Frames(bin_size) for name in ("total", *bands)}
    env = _Envelopes()
    ltas, hum = _Frames(LTAS_FRAME), _Frames(HUM_FRAME)
    speech_power, pause_power, all_power = np.zeros(LTAS_FRAME // 2 + 1), np.zeros(HUM_FRAME // 2 + 1), None
    speech_frames = pause_frames = 0
    speech_spans = [(a, b) for a, b in regions]
    window_l, window_h = np.hanning(LTAS_FRAME), np.hanning(HUM_FRAME)
    freqs_l = np.fft.rfftfreq(LTAS_FRAME, 1 / rate)
    sib_bins, mid_bins = (freqs_l >= 5000) & (freqs_l <= 10000), (freqs_l >= 1000) & (freqs_l <= 4000)
    sibilant_power = np.zeros(LTAS_FRAME // 2 + 1)
    frames_total = info.frames
    ltas_mask = _mask(speech_spans, frames_total // LTAS_FRAME + 1, LTAS_FRAME / rate)
    hum_mask = _mask(speech_spans, frames_total // HUM_FRAME + 1, HUM_FRAME / rate, pad=0.15)
    all_power = np.zeros(HUM_FRAME // 2 + 1)
    for chunk in iter_blocks(path, info, round(rate * BLOCK_SECONDS)):  # TW-1715: checked, errors are BAD_AUDIO
        x = np.asarray(chunk.mean(axis=1), dtype=np.float64)
        rows = cutters["total"].bins(x)
        env.total.append((rows * rows).mean(axis=1))
        for name in ("lf", "mid", "sib"):
            if name in bands:
                filtered = cutters[name].bins(bands[name](x))
                getattr(env, name).append((filtered * filtered).mean(axis=1))
        if "hp" in bands:
            hp = cutters["hp"].bins(bands["hp"](x))
            env.hp_peak.append(np.abs(hp).max(axis=1) if len(hp) else np.zeros(0))
            env.hp_rms.append(np.sqrt((hp * hp).mean(axis=1)) if len(hp) else np.zeros(0))
        for i, frame in ltas.feed(x):
            if i < len(ltas_mask) and ltas_mask[i]:
                power = np.abs(np.fft.rfft(frame * window_l)) ** 2
                speech_power += power
                speech_frames += 1
                if power[sib_bins].sum() > power[mid_bins].sum():  # an "s": where the esses sit (TW-1624)
                    sibilant_power += power
        for i, frame in hum.feed(x):
            power = np.abs(np.fft.rfft(frame * window_h)) ** 2
            all_power += power
            if i < len(hum_mask) and not hum_mask[i]:
                pause_power += power
                pause_frames += 1
    gone = {f"{m}{s}" for m in missing for s in ("", "_peak", "_rms")}  # bands this rate has not
    envelopes = {k: (np.concatenate(v) if v else np.zeros(0)) for k, v in vars_of(env).items() if k not in gone}
    hum_spectrum = pause_power / pause_frames if pause_frames else all_power / max(1, hum.index)
    speech_spectrum = speech_power / max(1, speech_frames)
    envelopes["sibilant_spectrum"] = sibilant_power
    return _Pass(envelopes, speech_spectrum, hum_spectrum, rate, pause_frames, frames_total / rate, bin_size / rate,
                 missing)  # fmt: skip


def vars_of(env: _Envelopes) -> dict[str, list[Array]]:
    return {
        "total": env.total,
        "lf": env.lf,
        "mid": env.mid,
        "sib": env.sib,
        "hp_peak": env.hp_peak,
        "hp_rms": env.hp_rms,
    }


def _events(flags: npt.NDArray[np.bool_], strength: Array, step: float) -> list[tuple[float, float]]:
    """Runs of True bins (``step`` seconds each) as (start seconds, strongest value), merged when 2 bins apart
    or less."""
    idx = np.flatnonzero(flags)
    if len(idx) == 0:
        return []
    events: list[tuple[float, float]] = []
    start, best = idx[0], strength[idx[0]]
    last = idx[0]
    for i in idx[1:]:
        if i - last > 2:
            events.append((round(float(start * step), 2), float(best)))
            start, best = i, strength[i]
        best = max(best, strength[i])
        last = i
    events.append((round(float(start * step), 2), float(best)))
    return events


def _times(events: list[tuple[float, float]]) -> list[float]:
    return [t for t, _ in sorted(events, key=lambda e: -e[1])[:MAX_TIMES]]


def _rate_severity(per_minute: float, mild: float, moderate: float, strong: float) -> Severity:
    if per_minute >= strong:
        return "strong"
    if per_minute >= moderate:
        return "moderate"
    return "mild" if per_minute >= mild else "none"


def spectrum_finding(spectrum: Array, rate: int, frames: int) -> Finding:
    freqs = np.fft.rfftfreq(LTAS_FRAME, 1 / rate)
    total = float(spectrum[(freqs >= 20) & (freqs <= 20000)].sum())
    measures: dict[str, float | str | None] = {}
    exists = {name: low < rate / 2 for name, low, _ in BANDS}  # TW-1715 (A-09): none above Nyquist
    for name, low, high in BANDS:
        band = float(spectrum[(freqs >= low) & (freqs < min(high, rate / 2))].sum())
        measures[f"{name}_db"] = round(_db(band) - _db(total), 1) if total > 0 and exists[name] else None
    for name, low, high in BANDS:  # TW-1624: absolute, so a cleanup's before and after compare band by band
        inside = spectrum[(freqs >= low) & (freqs < min(high, rate / 2))]
        measures[f"{name}_dbfs"] = _band_dbfs(inside, LTAS_FRAME) if total > 0 and exists[name] else None
    notes = []
    rumble = measures["rumble_db"]
    if isinstance(rumble, float) and rumble > -20:
        notes.append("much energy under 80 Hz (rumble, handling, proximity)")
    sib, presence = measures["sibilance_db"], measures["presence_db"]
    if isinstance(sib, float) and isinstance(presence, float) and sib > presence:
        notes.append("the 4-10 kHz band outweighs the presence band (bright or sibilant)")
    return Finding(
        "spectrum",
        detected=bool(notes),
        severity="mild" if notes else "none",
        confidence=round(min(1.0, frames / 500), 2),
        measures=measures,
        note="; ".join(notes) or "the long-term speech spectrum, by band, relative to the whole",
    )


def hum_finding(spectrum: Array, rate: int, pause_frames: int) -> Finding:
    freqs = np.fft.rfftfreq(HUM_FRAME, 1 / rate)
    db = 10 * np.log10(np.maximum(spectrum, EPS))
    best: tuple[int, list[float], list[float | None]] = (50, [0.0] * 6, [None] * 6)
    for base in (50, 60):
        prominences: list[float] = []
        levels: list[float | None] = []
        for k in range(1, 7):
            f = base * k
            near = (freqs >= f - 1.5) & (freqs <= f + 1.5)
            peak = db[near]
            flank = db[((freqs >= f - 15) & (freqs <= f - 5)) | ((freqs >= f + 5) & (freqs <= f + 15))]
            prominences.append(float(peak.max() - np.median(flank)) if len(peak) and len(flank) else 0.0)
            lobe = (freqs >= f - 3) & (freqs <= f + 3)  # the Hann window's main lobe: +-2 bins, 2.9 Hz
            levels.append(_band_dbfs(spectrum[lobe], HUM_FRAME) if len(peak) else None)
        if sum(p for p in prominences if p > 0) > sum(p for p in best[1] if p > 0):
            best = (base, prominences, levels)
    base, prominences, levels = best
    strong = [p for p in prominences if p >= 10]
    top = max(prominences) if prominences else 0.0
    # over the voice its harmonics make peaks too: then only the mains fundamental, under any voice, counts
    in_pauses = len(strong) >= 2 or prominences[0] >= 15
    detected = in_pauses if pause_frames else prominences[0] >= 10 and len(strong) >= 2
    severity: Severity = "none"
    if detected:
        severity = "strong" if top >= 25 else "moderate" if top >= 15 else "mild"
    source = 1.0 if pause_frames >= 10 else 0.6 if pause_frames else 0.3  # pauses show hum without the voice
    return Finding(
        "hum",
        detected,
        severity,
        round(min(1.0, len(strong) / 4 + 0.25) * source if detected else source * 0.8, 2),
        measures={
            "mains_hz": base if detected else None,
            "prominence_db": round(top, 1),
            "harmonics": len(strong),
            "measured_on": "pauses" if pause_frames else "everything",
            # TW-1624: each harmonic's prominence, so a cleanup knows which ones need a notch
            **{f"h{k}_db": round(p, 1) for k, p in enumerate(prominences, start=1)},
            # and its own level (dBFS): the 30 dB prominence of a -59 dBFS harmonic is near silence's doing
            **{f"h{k}_dbfs": level for k, level in enumerate(levels, start=1)},
        },
        note=f"peaks at {base} Hz and its harmonics above the spectrum around them"
        if detected
        else "no mains peaks above the spectrum around them",
    )


def noise_finding(
    floor_db: float | None, speech_db: float | None, spectrum: Array, rate: int, pause_frames: int
) -> Finding:
    if floor_db is None or speech_db is None:
        return Finding("noise", False, "none", 0.0, note="no speech or no pauses to measure")
    snr = round(speech_db - floor_db, 1)
    severity: Severity = "strong" if snr < 25 else "moderate" if snr < 35 else "mild" if snr < 45 else "none"
    freqs = np.fft.rfftfreq(HUM_FRAME, 1 / rate)
    total = float(spectrum[(freqs >= 20) & (freqs <= 20000)].sum())
    low = float(spectrum[(freqs >= 20) & (freqs < 200)].sum())
    high = float(spectrum[(freqs >= 4000) & (freqs <= 20000)].sum())
    colour = "rumble" if total and low / total > 0.5 else "hiss" if total and high / total > 0.5 else "broadband"
    return Finding(
        "noise",
        severity != "none",
        severity,
        1.0 if pause_frames >= 10 else 0.5,
        measures={"snr_db": snr, "floor_db": round(floor_db, 1), "colour": colour},
        note=f"speech {snr} dB above the floor of the pauses; the floor is mostly {colour}",
    )


def plosive_finding(env: dict[str, Array], speech: npt.NDArray[np.bool_], minutes: float, step: float) -> Finding:
    lf, total = env["lf"], env["total"]
    n = min(len(lf), len(total), len(speech))
    lf, total, speech = lf[:n], total[:n], speech[:n]
    if not speech.any():
        return Finding("plosives", False, "none", 0.0, note="no speech")
    reference = float(np.median(total[speech]))
    flags = speech & (lf > 0.5 * total) & (lf > 0.3 * reference)
    events = _events(flags, 10 * np.log10(np.maximum(lf, EPS) / max(reference, EPS)), step)
    per_minute = len(events) / max(minutes, 1e-9)
    severity = _rate_severity(per_minute, 0.1, 0.5, 2.0)
    return Finding(
        "plosives",
        severity != "none",
        severity,
        0.7 if events else 0.8,
        measures={"count": len(events), "per_minute": round(per_minute, 2)},
        times=_times(events),
        note="bursts under 80 Hz that dominate the voice for an instant (a 'p' or 'b' on the microphone)",
    )


def click_finding(  # noqa: PLR0917  (the pass's measurements, all needed)
    env: dict[str, Array],
    near: npt.NDArray[np.bool_],
    speech: npt.NDArray[np.bool_],
    minutes: float,
    floor: float,
    step: float,
) -> Finding:
    if "hp_peak" not in env:
        return _not_measurable("clicks", "above 3 kHz")
    peak, rms = env["hp_peak"], env["hp_rms"]
    total = env["total"][: len(speech)]
    reference = float(np.median(total[speech[: len(total)]])) if speech[: len(total)].any() else floor
    n = min(len(peak), len(near))
    peak, rms, near = peak[:n], rms[:n], near[:n]
    if n == 0:
        return Finding("clicks", False, "none", 0.0, note="nothing to measure")
    local = np.asarray(signal.medfilt(rms, 9), dtype=np.float64)  # the surroundings: +-40 ms
    crest = peak / np.maximum(local, EPS)
    own = peak / np.maximum(rms, EPS)
    audible = np.sqrt(max(reference, EPS)) * 10 ** (CLICK_AUDIBLE_DB / 20)  # TW-1623: spikes in digital silence
    flags = (
        near & (crest > CLICK_CREST) & (own > CLICK_OWN_CREST) & (peak > max(audible, 10 * np.sqrt(max(floor, EPS))))
    )
    events = _events(flags, 20 * np.log10(np.maximum(crest, EPS)), step)
    per_minute = len(events) / max(minutes, 1e-9)
    severity = _rate_severity(per_minute, 2.0, 5.0, 10.0)
    return Finding(
        "clicks",
        severity != "none",
        severity,
        0.4,
        measures={"count": len(events), "per_minute": round(per_minute, 2)},
        times=_times(events),
        note="short transients above 3 kHz far above their surroundings, near speech (mouth "
        "clicks; also keyboard or chair noises); candidates to listen to: a strong voice's own "
        "consonants can look alike",
    )


def _sibilant_band(spectrum: Array, rate: int) -> tuple[float | None, float | None]:
    """Where the esses' energy lies (TW-1624, for a de-esser's band): the sixth-octave bands from 3 to 14 kHz
    within 3 dB of the strongest, over the frames where 5-10 kHz outweighs 1-4 kHz. A voice's esses are often
    flat over several kHz (E0004: 3-10 kHz within 3 dB), so this is a band, not a peak."""
    if not spectrum.any():
        return None, None
    freqs = np.fft.rfftfreq(LTAS_FRAME, 1 / rate)
    edges = 3000 * 2 ** (np.arange(0, 14) / 6)
    edges = edges[edges < min(14000, rate / 2)]
    levels = []
    for lo, hi in itertools.pairwise(edges):
        inside = spectrum[(freqs >= lo) & (freqs < hi)]
        levels.append(_db(float(inside.mean())) if len(inside) else -np.inf)
    if not levels:
        return None, None
    strong = [i for i, level in enumerate(levels) if level >= max(levels) - 3]
    return round(float(edges[strong[0]]), -1), round(float(edges[strong[-1] + 1]), -1)


def sibilance_finding(  # noqa: PLR0917  (the pass's measurements, all needed)
    env: dict[str, Array],
    speech: npt.NDArray[np.bool_],
    minutes: float,
    spectrum: Array | None,
    rate: int,
    step: float,
) -> Finding:
    if "sib" not in env:
        return _not_measurable("sibilance", "5-10 kHz")
    sib, total = env["sib"], env["total"]
    n = min(len(sib), len(total), len(speech))
    sib, total, speech = sib[:n], total[:n], speech[:n]
    if not speech.any():
        return Finding("sibilance", False, "none", 0.0, note="no speech")
    low_hz, high_hz = _sibilant_band(spectrum, rate) if spectrum is not None else (None, None)
    reference = float(np.median(total[speech]))
    flags = speech & (sib > reference)
    events = _events(flags, 10 * np.log10(np.maximum(sib, EPS) / max(reference, EPS)), step)
    per_minute = len(events) / max(minutes, 1e-9)
    severity = _rate_severity(per_minute, 0.5, 2.0, 6.0)
    # TW-1624: how loud the esses' peaks are (the 5-10 kHz band in the loudest 5 % of the speech's 10 ms
    # windows): a de-esser lowers them without always taking them under the rate's threshold
    peak = round(_db(float(np.percentile(sib[speech], 95))), 1)
    return Finding(
        "sibilance",
        severity != "none",
        severity,
        0.6,
        measures={
            "count": len(events),
            "per_minute": round(per_minute, 2),
            "band_low_hz": low_hz,
            "band_high_hz": high_hz,
            "peak_dbfs": peak,
        },
        times=_times(events),
        note="windows where 5-10 kHz is as loud as typical speech (harsh 's' and 'sh')",
    )


def reverb_finding(total: Array, regions: Sequence[Span], floor: float, step: float) -> Finding:
    """How fast the level falls after each phrase, as a T60 estimate: from the phrase's last loud moment (10 dB
    under its typical level: the detector counts a reverb tail as speech, so its end is not the phrase's), the
    time between falling 5 dB and falling 25 dB (or to 5 dB over the floor), scaled to 60 dB, before the next
    phrase. A fall faster than a bin counts as one bin: a dry voice."""
    level = 10 * np.log10(np.maximum(total, EPS))
    floor_db = _db(floor)
    estimates: list[float] = []
    nexts = [a for a, _ in regions[1:]] + [np.inf] if regions else []
    for (start, end), following in zip(regions, nexts, strict=True):
        first, last = int(start / step), min(len(level), int(end / step))
        phrase = level[first:last]
        if len(phrase) < 20:
            continue
        loud = np.flatnonzero(phrase >= np.median(phrase) - 10)
        top = first + int(loud[-1])  # the last loud moment of the phrase
        stop = min(len(level), top + round(1 / step), int(following / step) if np.isfinite(following) else len(level))
        tail = level[top:stop]
        start_db = level[top]
        drop = min(25.0, start_db - floor_db - 5)
        if drop < 15 or len(tail) < 30:  # too little range above the floor, or no pause to fall into
            continue
        below5 = np.flatnonzero(tail <= start_db - 5)
        below = np.flatnonzero(tail <= start_db - drop)
        if not len(below):
            continue
        t5 = below5[0] if len(below5) else 0
        seconds = max(1, below[0] - t5) * step
        estimates.append(60 * seconds / (drop - 5))
    if not estimates:
        return Finding("reverb", False, "none", 0.0, note="no phrase end with enough range above the floor")
    t60 = float(np.median(estimates))
    spread = float(np.subtract(*np.percentile(estimates, [75, 25])))
    severity: Severity = "strong" if t60 > 0.8 else "moderate" if t60 > 0.5 else "mild" if t60 > 0.35 else "none"
    confidence = min(1.0, len(estimates) / 20) * (0.9 if spread <= 0.5 * t60 else 0.5)
    return Finding(
        "reverb",
        severity != "none",
        severity,
        round(confidence, 2),
        measures={"t60_s": round(t60, 2), "phrase_ends": len(estimates), "spread_s": round(spread, 2)},
        note="how fast the voice dies after a phrase (the voice's own fall counts too: an estimate)",
    )


def _not_measurable(problem: str, band: str) -> Finding:
    """TW-1715 (A-09): the file's sample rate has no such band (it lies above half the rate)."""
    return Finding(problem, False, "none", 0.0, measures={"measurable": "no"},
                   note=f"not measurable: the file's sample rate has no {band} band")  # fmt: skip


def _quietest(total: Array) -> float:
    """The level of the quietest 5 % of the file, digital silence left out: a reverb tail fills the pauses, so
    their floor would hide the very fall being measured."""
    audible = total[total > 1e-12]
    return float(np.percentile(audible, 5)) if len(audible) else EPS


def diagnose(path: Path, regions: Sequence[Span], floor_db: float | None, speech_db: float | None) -> VoiceDiagnosis:
    """Every finding for the voice export at ``path`` with its speech ``regions`` (file seconds) and the
    speech detector's noise floor and speech level (dB)."""
    read = _read(path, regions)
    env, rate, step = read.envelopes, read.rate, read.step
    n = len(env["total"])
    speech = _mask(regions, n, step)
    near = _mask(regions, n, step, pad=0.5)
    minutes = max(read.seconds / 60, 1e-9)
    pauses = env["total"][~near] if (~near).any() else env["total"]
    floor = float(np.percentile(pauses, 10)) if len(pauses) else EPS
    speech_seconds = round(sum(b - a for a, b in regions), 2)
    findings = [
        spectrum_finding(read.speech_spectrum, rate, int(speech.sum() * step * rate / LTAS_FRAME)),
        hum_finding(read.hum_spectrum, rate, read.pause_frames),
        noise_finding(floor_db, speech_db, read.hum_spectrum, rate, read.pause_frames),
        plosive_finding(env, speech, minutes, step),
        click_finding(env, near, speech, minutes, floor, step),
        sibilance_finding(env, speech, minutes, env["sibilant_spectrum"], rate, step),
        reverb_finding(env["total"], sorted(regions), _quietest(env["total"]), step),
    ]
    seconds = read.seconds
    return VoiceDiagnosis(round(seconds, 3), rate, speech_seconds, findings)
