"""TW-1716: the true peak of a file read in blocks equals the true peak of the whole file oversampled at once."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest
import soundfile as sf
from scipy import signal

from trackwright.analysis.dsp import amplitude_db
from trackwright.analysis.loudness import OVERSAMPLE, READ_SECONDS, measure_loudness

Signal = npt.NDArray[np.float64]


def whole_file_true_peak(x: Signal) -> float:
    """The reference: the whole file oversampled in one go (zeros before and after it, as in blocks)."""
    sample = float(np.abs(x).max())
    up = signal.resample_poly(x, OVERSAMPLE, 1, axis=0)
    return round(amplitude_db(max(sample, float(np.abs(up).max()))), 2)


def faded(x: Signal, rate: int) -> Signal:
    """Half a second of fade at each end, so the file's own edges add no step of their own."""
    ramp = np.sin(np.linspace(0, np.pi / 2, rate // 2)) ** 2
    x = x.copy()
    x[: len(ramp)] *= ramp[:, None] if x.ndim == 2 else ramp
    x[-len(ramp) :] *= ramp[::-1, None] if x.ndim == 2 else ramp[::-1]
    return x


@pytest.mark.parametrize("rate", [44100, 48000])
@pytest.mark.parametrize("kind", ["dc", "low", "dc_and_low"], ids=["dc offset", "20 Hz", "dc offset and 30 Hz"])
def test_low_frequencies_and_dc_across_block_edges(tmp_path: Path, rate: int, kind: str) -> None:
    seconds = 3 * READ_SECONDS + 2  # three internal block edges
    t = np.arange(round(seconds * rate)) / rate
    x = {
        "dc": np.full(len(t), 0.9),
        "low": 0.9 * np.sin(2 * np.pi * 20 * t + 0.3),
        "dc_and_low": 0.5 + 0.45 * np.sin(2 * np.pi * 30 * t),
    }[kind]
    data = faded(np.column_stack([x, 0.5 * x]), rate)
    path = tmp_path / f"{kind}-{rate}.wav"
    sf.write(path, data, rate, subtype="FLOAT")
    measured = measure_loudness(path).true_peak_dbtp
    assert measured == pytest.approx(whole_file_true_peak(data), abs=0.01)


def analytic(path: Path, rate: int, freq: float, phase: float, dbfs: float) -> float:
    t = np.arange(4 * rate) / rate
    x = 10 ** (dbfs / 20) * np.sin(2 * np.pi * freq * t + phase)
    sf.write(path, faded(np.column_stack([x, x]), rate), rate, subtype="FLOAT")  # no step at the ends
    return dbfs


@pytest.mark.parametrize("rate", [44100, 48000])
@pytest.mark.parametrize(("freq_share", "phase"), [(0.012, 0.0), (0.024, 0.7), (0.072, 1.3), (0.24, math.pi / 4)])
def test_sines_with_peaks_between_samples(tmp_path: Path, rate: int, freq_share: float, phase: float) -> None:
    """Sines whose real peak is known (their amplitude, -6 dBFS) at frequencies up to a quarter of the rate and
    phases that put it between samples: within the tolerance of EBU Tech 3341 for a true-peak meter (+0.2 / -0.4
    dB). These are analytic signals, not the EBU's own true-peak files."""
    expected = analytic(tmp_path / "s.wav", rate, freq_share * rate, phase, -6.0)
    measured = measure_loudness(tmp_path / "s.wav").true_peak_dbtp
    assert expected - 0.4 <= measured <= expected + 0.2


def test_a_file_shorter_than_the_filter_and_one_ending_in_a_block(tmp_path: Path) -> None:
    rate = 48000
    tiny = np.zeros((5, 2))
    tiny[2] = [0.5, -0.5]
    sf.write(tmp_path / "tiny.wav", tiny, rate, subtype="FLOAT")
    assert measure_loudness(tmp_path / "tiny.wav").true_peak_dbtp == pytest.approx(whole_file_true_peak(tiny), abs=0.01)
    t = np.arange(round(READ_SECONDS * rate) + 7) / rate  # ends seven samples into the second block
    x = np.column_stack([0.7 * np.sin(2 * np.pi * 997 * t)] * 2)
    sf.write(tmp_path / "edge.wav", x, rate, subtype="FLOAT")
    assert measure_loudness(tmp_path / "edge.wav").true_peak_dbtp == pytest.approx(whole_file_true_peak(x), abs=0.01)


@pytest.mark.parametrize("rate", [44100, 48000])
def test_tech3341_case_5_and_its_loudness(tmp_path: Path, rate: int) -> None:
    """-26 dBFS for 20 s, -20 dBFS for 20.1 s, -26 dBFS for 20 s (stereo 1 kHz): integrated -23.0 LUFS, as the
    powers give: (20 x 10^-2.6 + 20.1 x 10^-2 + 20 x 10^-2.6) / 60.1 is -23.00 LUFS."""

    def part(dbfs: float, seconds: float) -> Signal:
        t = np.arange(round(seconds * rate)) / rate
        return np.asarray(10 ** (dbfs / 20) * np.sin(2 * np.pi * 1000 * t), dtype=np.float64)

    x = np.concatenate([part(-26, 20), part(-20, 20.1), part(-26, 20)])
    sf.write(tmp_path / "case5.wav", np.column_stack([x, x]), rate, subtype="FLOAT")
    result = measure_loudness(tmp_path / "case5.wav")
    assert result.integrated_lufs == pytest.approx(-23.0, abs=0.1)
    assert result.true_peak_dbtp == pytest.approx(-20.0, abs=0.1)
