"""Loudness and true peak (TW-1603): ITU-R BS.1770-4 as used by EBU R128 (Tech 3341 and 3342).

- **K-weighting:** a high-shelf pre-filter and a high-pass (the "RLB" curve), designed for any sample rate
  with the formulas of the reference implementations; at 48 kHz they give the coefficients of BS.1770.
- **Integrated loudness:** 400 ms blocks with 75 % overlap, absolute gate at -70 LUFS, relative gate 10 LU
  below the ungated mean of the blocks above it.
- **Momentary / short-term:** the loudest 400 ms block and the loudest 3 s window (hop 100 ms).
- **Loudness range (LRA, EBU Tech 3342):** short-term values gated at -70 LUFS and 20 LU below their mean;
  the spread between their 10th and 95th percentiles.
- **True peak:** the signal oversampled 4x (polyphase FIR) and its largest absolute value, in dBTP.

The file is read in blocks: memory grows with the number of 100 ms steps, not with the samples. Channel
weights: 1.0 for the front channels, 0 for LFE and 1.41 for the surround channels, for six channels in the
usual 5.1 order and five in the 5.0 order; any other layout weighs every channel 1.0 (TW-1715); a mono file
is measured as one channel (it reads 3 dB lower than the same signal on two channels).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import numpy.typing as npt
from scipy import signal

from trackwright.analysis.dsp import KWeighting, amplitude_db, lufs
from trackwright.analysis.frames import AudioInfo, Framer, Frames, iter_blocks, probe

STEP = 0.1  # seconds between measurements
BLOCK_STEPS = 4  # 400 ms momentary block
SHORT_STEPS = 30  # 3 s short-term window
ABSOLUTE_GATE = -70.0
RELATIVE_GATE = -10.0
LRA_RELATIVE_GATE = -20.0
OVERSAMPLE = 4
READ_SECONDS = 10.0
SURROUND_WEIGHTS = (1.0, 1.0, 1.0, 0.0, 1.41, 1.41)  # L R C LFE Ls Rs
LFE = 3


@dataclass(frozen=True, slots=True)
class Loudness:
    info: AudioInfo
    integrated_lufs: float | None
    """None when every block is below the absolute gate (silence) or the file is shorter than 400 ms."""
    momentary_max_lufs: float | None
    short_term_max_lufs: float | None
    loudness_range_lu: float | None
    """None with fewer than two gated short-term values (a file shorter than about 3 s)."""
    sample_peak_dbfs: float
    true_peak_dbtp: float
    short_term: npt.NDArray[np.float64] = field(default_factory=lambda: np.zeros(0), repr=False, compare=False)
    """Short-term loudness (LUFS, 3 s window) every step; value ``i`` is the window ending at step ``i + 30``.
    -inf only where the window's K-weighted power is exactly zero (TW-1611: level changes between sections)."""
    step_seconds: float = STEP
    """The exact length of a step: ``round(rate * 0.1)`` samples (TW-1715: 99.95 ms at 11.025 kHz)."""


def channel_weights(channels: int) -> npt.NDArray[np.float64]:
    """BS.1770 weights by position. TW-1715 (A-10): a file does not say where its channels go, so the surround
    weights follow the usual order only where it is unambiguous: six channels are 5.1 (L R C LFE Ls Rs), five
    are 5.0 (L R C Ls Rs, as in EBU Tech 3341 case 6); any other layout weighs every channel 1.0 (in quad, the
    fourth channel was taken for an LFE and left out)."""
    if channels == len(SURROUND_WEIGHTS):
        return np.array(SURROUND_WEIGHTS)
    if channels == len(SURROUND_WEIGHTS) - 1:
        return np.array([w for i, w in enumerate(SURROUND_WEIGHTS) if i != LFE])
    return np.ones(channels)


class TruePeak:
    """The largest absolute value of the signal oversampled ``OVERSAMPLE`` times, over a file read in blocks.

    TW-1716 (A-04): each oversampled value depends on about ten input samples on either side, so the values
    near a block's end wait for the next block: the last ``MARGIN`` input samples are carried over with
    ``MARGIN`` more before them as context, and only values whose filter support is complete are counted. At
    the end of the file the rest is counted with zeros after it, as when the whole file is oversampled at once.
    """

    MARGIN = 32  # input samples; the polyphase filter reaches 10 on either side at 4x

    def __init__(self, channels: int) -> None:
        self.carry = np.zeros((0, channels))
        self.start = 0  # the file sample where ``carry`` begins
        self.counted = 0  # the file samples whose oversampled values are counted
        self.peak = 0.0

    def _count(self, up: npt.NDArray[np.float64], start: int, end: int) -> None:
        """Count the oversampled values of the file samples ``self.counted`` to ``end`` (``up`` from ``start``)."""
        if end > self.counted:
            values = up[(self.counted - start) * OVERSAMPLE : (end - start) * OVERSAMPLE]
            self.peak = max(self.peak, float(np.abs(values).max(initial=0.0)))
            self.counted = end

    def feed(self, block: npt.NDArray[np.float64]) -> None:
        joined = np.concatenate([self.carry, block])
        up = signal.resample_poly(joined, OVERSAMPLE, 1, axis=0)
        end = self.start + len(joined)
        self._count(up, self.start, end - self.MARGIN)
        keep = min(len(joined), end - self.counted + self.MARGIN)  # what is not counted yet, and its context
        self.carry, self.start = joined[len(joined) - keep :], end - keep

    def finish(self) -> float:
        """The true peak (linear), once every block has been fed."""
        if len(self.carry):
            self._count(
                signal.resample_poly(self.carry, OVERSAMPLE, 1, axis=0), self.start, self.start + len(self.carry)
            )
        return self.peak


def _windows(steps: npt.NDArray[np.float64], weights: npt.NDArray[np.float64], size: int) -> npt.NDArray[np.float64]:
    """Weighted mean power of every window of ``size`` consecutive 100 ms steps (one per step)."""
    if len(steps) < size:
        return np.zeros(0)
    power = steps @ weights  # per step, channels weighted and summed
    sums = np.convolve(power, np.ones(size), mode="valid")
    return np.asarray(sums / size, dtype=np.float64)


def _gated_mean(blocks: npt.NDArray[np.float64], relative: float) -> tuple[float | None, npt.NDArray[np.float64]]:
    """Mean power of the blocks that pass the absolute and the relative gate, and those blocks' loudness."""
    loud = np.array([lufs(p) for p in blocks])
    kept = blocks[loud > ABSOLUTE_GATE]
    if kept.size == 0:
        return None, np.zeros(0)
    threshold = lufs(float(kept.mean())) + relative
    final = blocks[(loud > ABSOLUTE_GATE) & (loud > threshold)]
    if final.size == 0:
        return None, np.zeros(0)
    return float(final.mean()), np.array([lufs(p) for p in final])


def measure_loudness(path: Path) -> Loudness:
    """Every measurement of the module for the audio file at ``path`` (read in blocks)."""
    info = probe(path)
    rate, channels = info.rate, info.channels
    frames = Frames.of(rate, STEP)  # TW-1715 (A-03): 1102 samples at 11.025 kHz are 99.95 ms, not 100
    weighting = KWeighting(rate, channels)
    framer = Framer(frames.size)
    steps: list[npt.NDArray[np.float64]] = []
    sample_peak = 0.0
    peaks = TruePeak(channels)
    block = max(frames.size, round(rate * READ_SECONDS) // frames.size * frames.size)
    for data in iter_blocks(path, info, block):  # TW-1715 (A-06): a NaN or inf sample is BAD_AUDIO, with its time
        sample_peak = max(sample_peak, float(np.abs(data).max(initial=0.0)))
        peaks.feed(data)
        filtered = weighting(data)
        rows = framer.cut(filtered * filtered)
        if len(rows):
            steps.append(rows.mean(axis=1))
    per_step = np.concatenate(steps) if steps else np.zeros((0, channels))
    weights = channel_weights(channels)
    blocks = _windows(per_step, weights, BLOCK_STEPS)
    shorts = _windows(per_step, weights, SHORT_STEPS)
    integrated, _ = _gated_mean(blocks, RELATIVE_GATE)
    _, short_gated = _gated_mean(shorts, LRA_RELATIVE_GATE)
    lra = None
    if short_gated.size >= 2:
        low, high = np.percentile(short_gated, [10, 95])
        lra = round(float(high - low), 2)
    momentary = lufs(float(blocks.max())) if blocks.size else -math.inf
    short = lufs(float(shorts.max())) if shorts.size else -math.inf
    return Loudness(
        info=info,
        integrated_lufs=round(lufs(integrated), 2) if integrated else None,
        momentary_max_lufs=round(momentary, 2) if momentary > ABSOLUTE_GATE else None,
        short_term_max_lufs=round(short, 2) if short > ABSOLUTE_GATE else None,
        loudness_range_lu=lra,
        sample_peak_dbfs=round(amplitude_db(sample_peak), 2),
        true_peak_dbtp=round(amplitude_db(max(peaks.finish(), sample_peak)), 2),
        step_seconds=frames.seconds,
        short_term=np.array([lufs(float(p)) for p in shorts]) if shorts.size else np.zeros(0),
    )
