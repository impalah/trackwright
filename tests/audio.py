"""Synthetic signals shared by the analysis tests (TW-1721, T-13).

Levels are stated the way each helper names them: ``tone`` by its RMS (a sine whose RMS is ``dbfs``), ``sine``
by its peak (``dbfs`` is the amplitude), ``noise`` by its RMS. New tests use these instead of a local copy.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import numpy.typing as npt
import soundfile as sf

Signal = npt.NDArray[np.float64]


def noise(seconds: float, rate: int, dbfs: float = -60.0, seed: int = 1) -> Signal:
    """White noise of RMS ``dbfs``."""
    return np.random.default_rng(seed).normal(0.0, 10 ** (dbfs / 20), int(seconds * rate))


def tone(seconds: float, rate: int, dbfs: float = -12.0, freq: float = 440.0) -> Signal:
    """A sine of RMS ``dbfs`` (its peak is 3 dB higher)."""
    t = np.arange(int(seconds * rate)) / rate
    return np.asarray(np.sqrt(2) * 10 ** (dbfs / 20) * np.sin(2 * np.pi * freq * t), dtype=np.float64)


def sine(dbfs: float, seconds: float, rate: int = 48_000, freq: float = 1000.0, phase: float = 0.0) -> Signal:
    """A sine of peak ``dbfs`` (as the EBU loudness test signals are given)."""
    t = np.arange(int(seconds * rate)) / rate
    return np.asarray(10 ** (dbfs / 20) * np.sin(2 * np.pi * freq * t + phase), dtype=np.float64)


def stereo(mono: Signal) -> Signal:
    return np.stack([mono, mono], axis=1)


def write_wav(path: Path, data: Signal, rate: int, subtype: str = "FLOAT") -> Path:
    sf.write(str(path), data, rate, subtype=subtype)
    return path
