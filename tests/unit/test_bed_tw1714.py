"""TW-1714: music beds keep the beat at their seams, never hang, never exceed the target, in linear time."""

from __future__ import annotations

import tracemalloc

import numpy as np
import numpy.typing as npt
import pytest

from trackwright.analysis.bed import plan_bed, render_bed, seam_times
from trackwright.analysis.music import Loop
from trackwright.core.render_specs import parse_bed
from trackwright.errors import PreconditionFailedError

RATE = 8000
GRID = 0.5


def clicks(seconds: float) -> npt.NDArray[np.float64]:
    """A click (one sample) every half second, on a quiet bed of noise so every sample is distinct."""
    rng = np.random.default_rng(7)
    x = 0.001 * rng.standard_normal(round(seconds * RATE))
    x[:: round(GRID * RATE)] = 1.0
    return x


def periodic(seconds: float, period: float = 1.0) -> npt.NDArray[np.float64]:
    """Noise repeating every ``period`` seconds: any loop of whole periods lines up exactly."""
    rng = np.random.default_rng(3)
    one = 0.3 * rng.standard_normal(round(period * RATE))
    return np.tile(one, round(seconds / period))


@pytest.mark.parametrize("fade", [0.1, 0.25])
def test_clicks_stay_on_their_grid_across_seams(fade: float) -> None:
    x = clicks(20.0)
    plan = plan_bed(Loop(2.0, 10.0, 1.0, fade), 20.0, target=60.0)
    assert plan.repeats == 5  # 20 + 5 x 8 = 60: the crossfade no longer shortens each seam
    assert plan.seconds == 60.0
    assert seam_times(plan) == [10.0, 18.0, 26.0, 34.0, 42.0]
    out = render_bed(x, RATE, plan)[:, 0]
    assert len(out) == 60 * RATE
    at = np.flatnonzero(out > 0.5)
    assert len(at) == 120  # one click per half second: none lost, none doubled at a seam
    assert np.allclose(at / RATE, np.arange(120) * GRID)
    assert np.allclose(out[at], 1.0, atol=1e-6)  # at full level, also inside the crossfades


def test_an_aligned_seam_has_no_level_bump() -> None:
    x = periodic(20.0)
    level = float(np.sqrt(np.mean(x**2)))
    plan = plan_bed(Loop(2.0, 10.0, 1.0, 0.25), 20.0, target=40.0)
    out = render_bed(x, RATE, plan)[:, 0]
    seam = round(seam_times(plan)[0] * RATE)
    region = out[seam : seam + round(0.25 * RATE)]
    assert 20 * np.log10(np.sqrt(np.mean(region**2)) / level) == pytest.approx(0.0, abs=0.1)
    assert np.allclose(region, x[round(2.0 * RATE) : round(2.25 * RATE)], atol=1e-9)  # equal gain: exact
    power = plan_bed(Loop(2.0, 10.0, 1.0, 0.25), 20.0, target=40.0, curve="equal_power")
    bumped = render_bed(x, RATE, power)[seam : seam + round(0.25 * RATE), 0]
    assert 20 * np.log10(np.sqrt(np.mean(bumped**2)) / level) > 2.0  # the +3 dB of A-01, for unrelated audio


def test_a_loop_not_longer_than_its_crossfade_is_refused() -> None:
    with pytest.raises(ValueError, match="longer than its crossfade"):
        plan_bed(Loop(2.0, 2.2, 1.0, 0.2), 20.0, target=600.0)  # A-02: this used to never return
    with pytest.raises(ValueError, match="shorter than the crossfade"):
        plan_bed(Loop(2.0, 10.0, 1.0, 0.5), 20.0, target=60.0, ending_start=19.8)
    for bed in ({"loop_start": 2.0, "loop_end": 2.2, "crossfade": 0.2, "target_seconds": 60.0},
                {"loop_start": 2.0, "loop_end": 2.2, "crossfade": 0.3, "target_seconds": 60.0}):  # fmt: skip
        with pytest.raises(PreconditionFailedError, match="longer than its crossfade"):
            parse_bed(bed)
    assert parse_bed({"loop_start": 2.0, "loop_end": 2.5, "crossfade": 0.3, "target_seconds": 60.0}).curve == (
        "equal_gain"
    )


def test_a_target_shorter_than_the_music_is_cut_with_a_fade() -> None:
    x = periodic(20.0)
    plan = plan_bed(Loop(2.0, 10.0, 1.0, 0.1), 20.0, target=12.0)
    assert (plan.pieces, plan.seconds, plan.repeats, plan.fade_out) == ([(0.0, 12.0)], 12.0, 0, 1.2)
    out = render_bed(x, RATE, plan)[:, 0]
    assert len(out) == 12 * RATE
    assert np.allclose(out[: 10 * RATE], x[: 10 * RATE])
    assert abs(out[-1]) < 1e-3 * np.max(np.abs(x))  # faded out, no cut at full level
    jump = plan_bed(Loop(2.0, 10.0, 1.0, 0.1), 20.0, target=5.0, ending_start=15.0)
    assert jump.pieces == [(0.0, 2.0), (15.0, 18.0)]  # the intro, then the ending up to the target
    assert len(render_bed(x, RATE, jump)) == 5 * RATE


def test_no_music_after_the_loop_fades_out_what_is_left() -> None:
    x = periodic(10.0)
    plan = plan_bed(Loop(2.0, 9.95, 1.0, 0.2), 9.95, target=30.0)  # the loop ends 0.05 s before the file does
    out = render_bed(x[: round(9.95 * RATE)], RATE, plan)
    assert len(out) == round(plan.seconds * RATE)
    assert np.isfinite(out).all()
    assert np.max(np.abs(out)) <= np.max(np.abs(x)) * 1.01


def test_a_long_bed_is_written_into_one_array() -> None:
    """Linear work (A-08): growing the bed by concatenation holds the old and the new copy at every seam, about
    twice the result. Measured in memory, not in seconds: the clock failed on a busy CI machine (TW-1724)."""
    x = periodic(30.0)
    plan = plan_bed(Loop(2.0, 26.0, 1.0, 0.25), 30.0, target=40 * 60.0)
    tracemalloc.start()
    try:
        out = render_bed(x, RATE, plan)
        _now, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(out) == round(plan.seconds * RATE)
    assert peak < 1.25 * out.nbytes
