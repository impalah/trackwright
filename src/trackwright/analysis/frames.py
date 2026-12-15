"""One way to read audio for every analysis (TW-1715, review findings A-03, A-06 and A-12).

- :func:`iter_blocks`: the file in blocks, each checked: a read error is ``BAD_AUDIO``, and so is a sample that
  is not a number (NaN or infinite), with the time of the first one: one such sample used to corrupt a whole
  measurement without a word.
- :class:`Frames` and :class:`Framer`: a stream cut into frames of a whole number of samples, whose length in
  seconds is ``size / rate`` exactly. A 10 ms frame at 22.05 kHz is 220 samples, 9.977 ms: counting it as 10 ms
  put an event at 3,500 s at 3,507.94 s.
- :func:`iter_frames`: both together, with an optional ``prepare`` step (filters, a downmix) that runs on every
  block in order, so filter states carry over from block to block.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
import soundfile as sf

from trackwright.errors import NotFoundError, PreconditionFailedError

Array = npt.NDArray[np.float64]
BLOCK_SECONDS = 10.0


@dataclass(frozen=True, slots=True)
class AudioInfo:
    """What the file header says; nothing has been read beyond it."""

    format: str
    subtype: str
    rate: int
    channels: int
    frames: int

    @property
    def seconds(self) -> float:
        return self.frames / self.rate if self.rate else 0.0


def open_error(path: Path, exc: Exception) -> PreconditionFailedError:
    return PreconditionFailedError(
        f"not an audio file soundfile can read (WAV, AIFF, FLAC, Ogg): {path.name}",
        code="BAD_AUDIO",
        details={"path": str(path), "reason": str(exc)},
    )


def probe(path: Path) -> AudioInfo:
    """The header of ``path``: NOT_FOUND if it is not a file, BAD_AUDIO if it is not readable audio."""
    if not path.is_file():
        raise NotFoundError(f"audio file not found: {path}", code="NOT_FOUND", details={"path": str(path)})
    try:
        info = sf.info(str(path))
    except (RuntimeError, sf.LibsndfileError) as exc:  # LibsndfileError is a RuntimeError in soundfile
        raise open_error(path, exc) from exc
    return AudioInfo(
        format=str(info.format),
        subtype=str(info.subtype),
        rate=int(info.samplerate),
        channels=int(info.channels),
        frames=int(info.frames),
    )


def read_error(path: Path, exc: Exception) -> PreconditionFailedError:
    return PreconditionFailedError(
        f"could not read {path.name} to the end", code="BAD_AUDIO", details={"path": str(path), "reason": str(exc)}
    )


def iter_blocks(path: Path, info: AudioInfo, block: int) -> Iterator[Array]:
    """The samples of ``path`` in blocks of ``block`` frames (frames x channels, float64), each checked."""
    start = 0
    try:
        for chunk in sf.blocks(str(path), blocksize=max(1, block), dtype="float64", always_2d=True):
            data = np.asarray(chunk, dtype=np.float64)
            finite = np.isfinite(data).all(axis=1)
            if not finite.all():
                at = (start + int(np.flatnonzero(~finite)[0])) / info.rate
                raise PreconditionFailedError(
                    f"{path.name} has a sample that is not a number (NaN or infinite) at {at:.3f} s: nothing can be "
                    "measured on it; export it again",
                    code="BAD_AUDIO",
                    details={"path": str(path), "seconds": round(at, 6)},
                )
            start += len(data)
            yield data
    except (RuntimeError, sf.LibsndfileError) as exc:  # LibsndfileError is a RuntimeError in soundfile
        raise read_error(path, exc) from exc


@dataclass(frozen=True, slots=True)
class Frames:
    """Frames of ``size`` samples at ``rate``: frame ``i`` starts at ``i * size / rate`` seconds, exactly."""

    rate: int
    size: int

    @classmethod
    def of(cls, rate: int, seconds: float) -> Frames:
        return cls(rate, max(1, round(rate * seconds)))

    @property
    def seconds(self) -> float:
        return self.size / self.rate

    @property
    def per_second(self) -> float:
        return self.rate / self.size

    def time(self, index: float) -> float:
        return index * self.size / self.rate

    def index(self, seconds: float) -> int:
        """The frame nearest to starting at ``seconds``."""
        return round(seconds * self.rate / self.size)


class Framer:
    """Cuts a stream of chunks (1-D, or 2-D with channels) into frames of ``size`` samples; what does not fill a
    frame waits for the next chunk (:meth:`rest` gives it at the end)."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.pending: Array | None = None
        self.count = 0

    def cut(self, chunk: Array) -> Array:
        """The whole frames now available: ``(n, size)`` for a 1-D stream, ``(n, size, channels)`` for 2-D."""
        data = chunk if self.pending is None else np.concatenate([self.pending, chunk])
        whole = len(data) // self.size
        self.pending = data[whole * self.size :]
        self.count += whole
        return data[: whole * self.size].reshape(whole, self.size, *data.shape[1:])

    def rest(self) -> Array:
        """The samples left over after the last chunk (fewer than ``size``)."""
        return self.pending if self.pending is not None else np.zeros(0)


def iter_frames(
    path: Path,
    frame_seconds: float,
    prepare: Callable[[Array], Array] | None = None,
    *,
    block_seconds: float = BLOCK_SECONDS,
) -> tuple[AudioInfo, Frames, Framer, Iterator[Array]]:
    """The file's frames of about ``frame_seconds`` (exactly ``frames.seconds``), block after block.

    ``prepare`` turns each checked block (frames x channels) into the stream to cut (a filter, a downmix);
    without it, the block itself. The iterator yields the frames of each block; the framer keeps the samples
    of an incomplete last frame (``framer.rest()`` once the iterator is exhausted)."""
    info = probe(path)
    frames = Frames.of(info.rate, frame_seconds)
    framer = Framer(frames.size)
    block = max(frames.size, round(info.rate * block_seconds) // frames.size * frames.size)

    def run() -> Iterator[Array]:
        for data in iter_blocks(path, info, block):
            yield framer.cut(prepare(data) if prepare is not None else data)

    return info, frames, framer, run()


def read_mono(path: Path, info: AudioInfo, *, block_seconds: float = BLOCK_SECONDS) -> npt.NDArray[np.float32]:
    """The whole file as one float32 channel (the mean of its channels), read in checked blocks (TW-1717, A-07):
    the stereo float64 file is never held at once, so 10 minutes of stereo take 115 MB instead of 460."""
    out = np.empty(info.frames, dtype=np.float32)  # filled in place: no second copy to join the pieces
    filled = 0
    for block in iter_blocks(path, info, round(info.rate * block_seconds)):
        if filled + len(block) > len(out):  # the header undercounted (some compressed formats): grow
            out = np.concatenate([out, np.empty(filled + len(block) - len(out), dtype=np.float32)])
        out[filled : filled + len(block)] = block.mean(axis=1)
        filled += len(block)
    return out[:filled]
