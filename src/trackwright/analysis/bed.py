"""A music bed of a given length (TW-1617, TW-1714): the music to the end of its loop, back to the loop's start as
many times as fit, and the ending; never stretched (TW-1723: moved out of :mod:`trackwright.analysis.music`)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np

from trackwright.analysis.music import Audio, Loop

Curve = Literal["equal_gain", "equal_power"]


@dataclass(frozen=True, slots=True)
class BedPlan:
    pieces: list[tuple[float, float]]
    """Source spans in order: the intro, the repeats of the loop, the ending."""
    seconds: float
    repeats: int
    crossfade: float
    curve: Curve = "equal_gain"
    fade_out: float = 0.0
    """TW-1714 (A-11): music longer than the target even without repeats is cut at the target, with this fade."""


MAX_TRIM_FADE = 2.0
"""The fade out of a bed cut at its target, seconds (a tenth of the target when shorter)."""


def plan_bed(
    loop: Loop,
    total: float,
    target: float,
    *,
    ending_start: float | None = None,
    crossfade: float | None = None,
    curve: Curve = "equal_gain",
) -> BedPlan:
    """A bed the nearest to ``target`` seconds without going over (never stretched).

    By default the music plays to the end of the loop, goes back to its start as many times as fit, and on the
    last pass carries on to the end of the file: the only artificial seams are the loop's own (TW-1617: the
    user found that clearly better than jumping to a separate ending). With ``ending_start`` the last pass
    jumps there instead.

    TW-1714 (A-01): at each seam the next piece starts on time and fades in over ``crossfade`` seconds while the
    music that followed the previous piece in the file fades out, so pieces keep their length and the beat
    stays on its grid. Music longer than the target is cut there with a fade out (A-11)."""
    if ending_start is not None and ending_start < loop.end:
        raise ValueError("the ending starts inside the loop: choose an earlier loop or a later ending")
    fade = loop.crossfade if crossfade is None else crossfade
    span = loop.end - loop.start
    if fade < 0 or span <= fade + 1e-9:  # A-02: a loop not longer than its crossfade would never fill the target
        raise ValueError(f"the loop ({span:g} s) must be longer than its crossfade ({fade:g} s)")
    if ending_start is not None and total - ending_start < fade:
        raise ValueError(f"the ending ({total - ending_start:g} s) is shorter than the crossfade ({fade:g} s)")

    def build(repeats: int) -> list[tuple[float, float]]:
        if ending_start is None:
            if repeats == 0:
                return [(0.0, total)]
            return [(0.0, loop.end), *([(loop.start, loop.end)] * (repeats - 1)), (loop.start, total)]
        intro = [(0.0, loop.start)] if loop.start > 0 else []
        return [*intro, *([(loop.start, loop.end)] * repeats), (ending_start, total)]

    base = sum(b - a for a, b in build(0))  # every repeat adds one loop: base + repeats * span
    repeats = max(0, math.floor((target - base) / span + 1e-9))
    pieces = build(repeats)
    if base <= target + 1e-9:
        return BedPlan(pieces, round(sum(b - a for a, b in pieces), 3), repeats, fade, curve)
    cut: list[tuple[float, float]] = []
    left = target
    for a, b in pieces:
        if left <= 0:
            break
        cut.append((a, min(b, a + left)))
        left -= b - a
    return BedPlan(cut, round(target, 3), 0, fade, curve, fade_out=round(min(MAX_TRIM_FADE, target / 10), 3))


def _fades(count: int, curve: Curve) -> tuple[Audio, Audio]:
    """Fade-in and fade-out gains over ``count`` samples. Equal gain (they sum to 1) for a seam between two
    passes of the same music, which add in phase; equal power (squares sum to 1) for unrelated audio."""
    t = (np.arange(count) + 0.5) / count * (np.pi / 2)
    if curve == "equal_power":
        return np.sin(t)[:, None], np.cos(t)[:, None]
    fade_in = np.sin(t) ** 2
    return fade_in[:, None], (1.0 - fade_in)[:, None]


def render_bed(data: Audio, rate: int, plan: BedPlan) -> Audio:
    """The pieces placed end to end, each seam crossfaded over the start of the next piece (TW-1714).

    The fading-out part is the audio that followed the previous piece in the file; where the file has less
    left than the crossfade, what there is fades out early. Written into one preallocated array (A-08)."""
    audio = np.asarray(data, dtype=np.float64)
    if audio.ndim == 1:
        audio = audio[:, None]
    spans = [(round(a * rate), round(b * rate)) for a, b in plan.pieces]
    out = np.zeros((sum(b - a for a, b in spans), audio.shape[1]))
    fade = round(plan.crossfade * rate)
    position = 0
    for index, (a, b) in enumerate(spans):
        piece = audio[a:b]
        out[position : position + len(piece)] = piece
        count = min(fade, len(piece))
        if index and count:
            fade_in, fade_out = _fades(count, plan.curve)
            after = spans[index - 1][1]
            tail = audio[after : after + count]
            if len(tail) < count:  # the file ends sooner: fade what there is out early
                tail = np.concatenate([tail * _fades(len(tail), "equal_gain")[1] if len(tail) else tail,
                                       np.zeros((count - len(tail), audio.shape[1]))])  # fmt: skip
            out[position : position + count] = piece[:count] * fade_in + tail * fade_out
        position += len(piece)
    trim = round(plan.fade_out * rate)
    if trim:
        out[-trim:] *= _fades(trim, "equal_gain")[1]
    return out


def seam_times(plan: BedPlan) -> list[float]:
    """Where each seam falls in the bed, seconds from its start: where the next piece begins (TW-1714: its
    crossfade follows the seam, so the pieces keep their length and the beat its place)."""
    times, position = [], 0.0
    for index, (start, end) in enumerate(plan.pieces):
        if index:
            times.append(round(position, 3))
        position += end - start
    return times
