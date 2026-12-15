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

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import numpy.typing as npt
from scipy import signal

from trackwright.analysis.frames import iter_blocks, probe
from trackwright.analysis.voice_findings import (
    BAND_EDGES,
    EPS,
    HUM_FRAME,
    LTAS_FRAME,
    Array,
    Span,
    VoiceDiagnosis,
    _quietest,
    click_finding,
    hum_finding,
    noise_finding,
    plosive_finding,
    reverb_finding,
    sibilance_finding,
    spectrum_finding,
)

BIN = 0.01  # seconds: every envelope is kept in bins of about 10 ms (exactly round(rate * BIN) samples)
BLOCK_SECONDS = 30.0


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
