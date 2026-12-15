"""Shared signal arithmetic (TW-1715, A-12): decibels, LUFS and the K-weighting of ITU-R BS.1770.

One place for what several analyses used to write each in their own way.
"""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt
from scipy import signal

Array = npt.NDArray[np.float64]
Coefficients = tuple[Array, Array]

SILENT_DB = -240.0
"""The level reported for exact digital silence (the log of zero)."""
LUFS_OFFSET = -0.691


def amplitude_db(value: float, floor: float = SILENT_DB) -> float:
    """20 log10 of an amplitude (a peak, an RMS); ``floor`` for zero."""
    return 20.0 * math.log10(value) if value > 0 else floor


def power_db(power: float, floor: float = SILENT_DB) -> float:
    """10 log10 of a power (a mean square), never under ``floor``."""
    return max(10.0 * math.log10(power), floor) if power > 0 else floor


def power_db_array(power: Array, floor: float = SILENT_DB) -> Array:
    """:func:`power_db` element by element."""
    with np.errstate(divide="ignore"):
        return np.asarray(np.where(power > 0, np.maximum(10.0 * np.log10(power), floor), floor), dtype=np.float64)


def lufs(power: float) -> float:
    """Loudness of a K-weighted mean power (channels weighted and summed); -inf for zero."""
    return LUFS_OFFSET + 10 * math.log10(power) if power > 0 else -math.inf


def k_weighting(rate: int) -> tuple[Coefficients, Coefficients]:
    """The two biquads of BS.1770 for ``rate``: (high shelf), (high pass), designed with the formulas of the
    reference implementations; at 48 kHz they give the coefficients of the standard."""
    f0, gain_db, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = math.tan(math.pi * f0 / rate)
    vh = 10 ** (gain_db / 20)
    vb = vh**0.4996667741545416
    a0 = 1 + k / q + k * k
    shelf = (
        np.array([(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0]),
        np.array([1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]),
    )
    f0, q = 38.13547087602444, 0.5003270373238773
    k = math.tan(math.pi * f0 / rate)
    a0 = 1 + k / q + k * k
    highpass = (np.array([1.0, -2.0, 1.0]), np.array([1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]))
    return shelf, highpass


class KWeighting:
    """The K-weighting filter over a file read in blocks: its state carries from one block to the next."""

    def __init__(self, rate: int, channels: int) -> None:
        (self.b1, self.a1), (self.b2, self.a2) = k_weighting(rate)
        self.z1 = np.zeros((2, channels))
        self.z2 = np.zeros((2, channels))

    def __call__(self, block: Array) -> Array:
        """``block`` (frames x channels) K-weighted."""
        filtered, self.z1 = signal.lfilter(self.b1, self.a1, block, axis=0, zi=self.z1)
        filtered, self.z2 = signal.lfilter(self.b2, self.a2, filtered, axis=0, zi=self.z2)
        return np.asarray(filtered, dtype=np.float64)
