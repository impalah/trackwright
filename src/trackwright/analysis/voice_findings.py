"""The findings of the voice diagnostics (TW-1623), each from what one reading pass measured
(:mod:`trackwright.analysis.voice` reads the file; TW-1723 moved the findings here). The thresholds are starting
values, chosen on synthetic signals and checked on a real episode (TW-1623); they are not standards."""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import numpy.typing as npt
from scipy import signal

Array = npt.NDArray[np.float64]
Span = tuple[float, float]
Severity = Literal["none", "mild", "moderate", "strong"]
LTAS_FRAME = 4096
HUM_FRAME = 32768  # 1.46 Hz at 48 kHz (50 and 60 Hz apart); 0.68 s, so pauses of 1 s count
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


BAND_EDGES: dict[str, tuple[float, float | None]] = {
    "lf": (20, 80),
    "mid": (1000, 4000),
    "sib": (5000, 10000),
    "hp": (3000, None),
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


MAINS_HZ = (50, 60)
HUM_HARMONICS = 6  # the fundamental and five harmonics
HUM_PEAK_HZ = 1.5  # a harmonic's peak: this close to k x mains
HUM_FLANK_HZ = (5.0, 15.0)  # the spectrum around it: this far on each side
HUM_LOBE_HZ = 3.0  # the Hann window's main lobe (+-2 bins, 2.9 Hz): the harmonic's own level
HUM_PROMINENT_DB = 10.0  # a harmonic this far above its flanks counts
HUM_FUNDAMENTAL_DB = 15.0  # the fundamental alone, this far above, is enough in the pauses
HUM_MODERATE_DB = 15.0  # the most prominent harmonic: moderate from here
HUM_STRONG_DB = 25.0  # and strong from here


def _harmonics(spectrum: Array, db: Array, freqs: Array, base: int) -> tuple[list[float], list[float | None]]:
    """Each harmonic's prominence over its flanks (dB) and its own level (dBFS, None if out of the spectrum)."""
    near, far = HUM_FLANK_HZ
    prominences: list[float] = []
    levels: list[float | None] = []
    for k in range(1, HUM_HARMONICS + 1):
        f = base * k
        peak = db[(freqs >= f - HUM_PEAK_HZ) & (freqs <= f + HUM_PEAK_HZ)]
        flank = db[((freqs >= f - far) & (freqs <= f - near)) | ((freqs >= f + near) & (freqs <= f + far))]
        prominences.append(float(peak.max() - np.median(flank)) if len(peak) and len(flank) else 0.0)
        lobe = (freqs >= f - HUM_LOBE_HZ) & (freqs <= f + HUM_LOBE_HZ)
        levels.append(_band_dbfs(spectrum[lobe], HUM_FRAME) if len(peak) else None)
    return prominences, levels


def _mains(spectrum: Array, rate: int) -> tuple[int, list[float], list[float | None]]:
    """The mains frequency whose harmonics stand out more in total, with their prominences and levels."""
    freqs = np.fft.rfftfreq(HUM_FRAME, 1 / rate)
    db = 10 * np.log10(np.maximum(spectrum, EPS))
    best: tuple[int, list[float], list[float | None]] = (MAINS_HZ[0], [0.0] * HUM_HARMONICS, [None] * HUM_HARMONICS)
    for base in MAINS_HZ:
        prominences, levels = _harmonics(spectrum, db, freqs, base)
        if sum(p for p in prominences if p > 0) > sum(p for p in best[1] if p > 0):
            best = (base, prominences, levels)
    return best


def hum_finding(spectrum: Array, rate: int, pause_frames: int) -> Finding:
    base, prominences, levels = _mains(spectrum, rate)
    strong = [p for p in prominences if p >= HUM_PROMINENT_DB]
    top = max(prominences) if prominences else 0.0
    # over the voice its harmonics make peaks too: then only the mains fundamental, under any voice, counts
    in_pauses = len(strong) >= 2 or prominences[0] >= HUM_FUNDAMENTAL_DB
    detected = in_pauses if pause_frames else prominences[0] >= HUM_PROMINENT_DB and len(strong) >= 2
    severity: Severity = "none"
    if detected:
        severity = "strong" if top >= HUM_STRONG_DB else "moderate" if top >= HUM_MODERATE_DB else "mild"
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
