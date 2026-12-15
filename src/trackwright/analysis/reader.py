"""Reading audio files in blocks into per-window levels (soundfile + numpy)."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
import soundfile as sf

from trackwright.analysis.dsp import SILENT_DB, amplitude_db, power_db_array
from trackwright.analysis.frames import Array, AudioInfo, iter_frames, open_error
from trackwright.errors import PreconditionFailedError

DEFAULT_WINDOW = 0.020  # seconds; short enough for the gaps of speech, long enough to smooth a waveform
DIGITAL_SILENCE_DB = -120.0
"""Windows quieter than this count as digital silence: Cubase exports the silence between events as residue of
about 5e-9 (-166 dBFS), not as exact zeros (TW-1616); no room noise or 24-bit dither is this quiet."""
_DIGITAL_POWER = 10 ** (DIGITAL_SILENCE_DB / 10)
BLOCK_WINDOWS = 500  # windows read per block (10 s at the default window)


@dataclass(frozen=True, slots=True)
class Levels:
    """One level per window of the whole file, all channels together.

    The level of a window is the RMS over its samples **and** its channels (power average): content on one
    channel counts, and out-of-phase channels do not cancel as they would in a mono sum.
    """

    info: AudioInfo
    window: float
    rms_db: npt.NDArray[np.float64]
    digital_silence: npt.NDArray[np.bool_]
    """True where the window is digital silence: under -120 dBFS (TW-1616: Cubase exports silence as residue,
    not as exact zeros)."""
    peak_db: float
    rms_total_db: float

    @property
    def seconds(self) -> float:
        return self.info.seconds

    def window_start(self, index: int) -> float:
        return index * self.window

    def window_end(self, index: int) -> float:
        return min((index + 1) * self.window, self.seconds)


AFCONVERT_SUFFIXES = frozenset({".m4a", ".aac", ".mp4", ".m4b", ".caf"})
DECODE_TIMEOUT = 900.0


def _readable(path: Path) -> bool:
    try:
        sf.info(str(path))
    except RuntimeError:  # soundfile.LibsndfileError is one (TW-1724)
        return False
    return True


@contextmanager
def decoded(path: Path) -> Iterator[Path]:
    """``path`` itself when soundfile reads it; an AAC/ALAC file decoded by macOS ``afconvert`` into a temporary
    32-bit float WAV otherwise (TW-1603: libsndfile cannot read AAC). The temporary file is removed on exit."""
    afconvert = shutil.which("afconvert")
    if not path.is_file() or path.suffix.lower() not in AFCONVERT_SUFFIXES or afconvert is None or _readable(path):
        yield path
        return
    with tempfile.TemporaryDirectory(prefix="trackwright-decode-") as folder:
        out = Path(folder) / "decoded.wav"
        try:
            subprocess.run(  # noqa: S603 - fixed program, paths as separate arguments
                [afconvert, "-f", "WAVE", "-d", "LEF32", str(path), str(out)],
                check=True,
                capture_output=True,
                timeout=DECODE_TIMEOUT,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
            raise open_error(path, exc) from exc
        yield out


def measure(path: Path, *, window: float = DEFAULT_WINDOW) -> Levels:
    """Read ``path`` in blocks and return the level of every window (the last one may be shorter)."""
    if not 0.001 <= window <= 1.0:
        raise PreconditionFailedError("the analysis window must be between 1 ms and 1 s", code="BAD_REQUEST")
    totals = {"peak": 0.0, "energy": 0.0, "count": 0}

    def squares(block: Array) -> Array:
        totals["peak"] = max(totals["peak"], float(np.abs(block).max(initial=0.0)))
        squared = block * block
        totals["energy"] += float(squared.sum())
        totals["count"] += block.size
        return squared

    info, frames, framer, cut = iter_frames(path, window, squares, block_seconds=window * BLOCK_WINDOWS)
    means = [rows.mean(axis=(1, 2)) for rows in cut if len(rows)]
    rest = framer.rest()
    if len(rest):  # a shorter last window
        means.append(np.array([rest.mean()]))
    power = np.concatenate(means) if means else np.zeros(0, dtype=np.float64)
    count = int(totals["count"])
    return Levels(
        info=info,
        window=frames.seconds,
        rms_db=power_db_array(power, SILENT_DB),
        digital_silence=power < _DIGITAL_POWER,
        peak_db=amplitude_db(totals["peak"], SILENT_DB),
        rms_total_db=amplitude_db(math.sqrt(totals["energy"] / count), SILENT_DB) if count else SILENT_DB,
    )
