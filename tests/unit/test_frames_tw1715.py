"""TW-1715: one frame reader for every analysis: exact times at any rate, bad samples refused, odd layouts."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest
import soundfile as sf

from trackwright.analysis.frames import Framer, Frames, iter_frames
from trackwright.analysis.leveling import k_power_bins
from trackwright.analysis.loudness import SHORT_STEPS, measure_loudness
from trackwright.analysis.reader import measure
from trackwright.analysis.speech import detect_speech
from trackwright.analysis.voice import diagnose
from trackwright.errors import PreconditionFailedError

ONSET = 589.0  # late in the file: a frame length off by 0.23 % puts it 1.3 s away


def late_voice(path: Path, rate: int) -> Path:
    """Ten minutes of near silence with a voice-like tone from ``ONSET`` for 3 s, and a 40 Hz burst (a plosive)
    half a second after its start."""
    rng = np.random.default_rng(5)
    x = 1e-4 * rng.standard_normal(600 * rate)
    t = np.arange(3 * rate) / rate
    start = round(ONSET * rate)
    x[start : start + len(t)] += 0.1 * np.sin(2 * np.pi * 300 * t)
    burst = round((ONSET + 0.5) * rate)
    x[burst : burst + round(0.05 * rate)] += 0.8 * np.sin(2 * np.pi * 40 * t[: round(0.05 * rate)])
    sf.write(path, x, rate, subtype="FLOAT")
    return path


@pytest.mark.parametrize("rate", [22050, 11025])
def test_a_late_event_is_found_at_its_time(tmp_path: Path, rate: int) -> None:
    path = late_voice(tmp_path / f"voice-{rate}.wav", rate)
    speech = detect_speech(path)
    assert speech.regions
    assert speech.regions[0].start == pytest.approx(ONSET, abs=0.05)
    bins, per_second = k_power_bins(path)
    assert per_second == rate / round(rate * 0.01)
    first = int(np.flatnonzero(bins > 1e-4)[0])
    assert first / per_second == pytest.approx(ONSET, abs=0.02)
    voice = diagnose(path, [(r.start, r.end) for r in speech.regions], speech.noise_floor_db, speech.speech_level_db)
    plosives = next(f for f in voice.findings if f.problem == "plosives")
    assert plosives.times
    assert plosives.times[0] == pytest.approx(ONSET + 0.5, abs=0.03)
    loud = measure_loudness(path)
    assert loud.step_seconds == round(rate * 0.1) / rate
    rising = int(np.flatnonzero(loud.short_term > -60)[0])  # the first 3 s window that reaches the tone
    assert (rising + SHORT_STEPS) * loud.step_seconds == pytest.approx(ONSET, abs=0.15)


def bad(tmp_path: Path, value: float, rate: int = 8000) -> Path:
    x = 0.1 * np.sin(2 * np.pi * 300 * np.arange(5 * rate) / rate)
    x[round(2.5 * rate)] = value
    path = tmp_path / f"bad-{value}.wav"
    sf.write(path, np.column_stack([x, x]), rate, subtype="FLOAT")
    return path


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_a_sample_that_is_not_a_number_is_refused_with_its_time(tmp_path: Path, value: float) -> None:
    path = bad(tmp_path, value)
    for analysis in (measure_loudness, detect_speech, measure, k_power_bins, lambda p: diagnose(p, [], None, None)):
        with pytest.raises(PreconditionFailedError) as refused:
            analysis(path)
        assert refused.value.code == "BAD_AUDIO"
        assert refused.value.details["seconds"] == pytest.approx(2.5)


def test_files_that_are_not_audio_are_bad_audio_everywhere(tmp_path: Path) -> None:
    text = tmp_path / "notes.wav"
    text.write_text("not audio", encoding="utf-8")
    for analysis in (k_power_bins, lambda p: diagnose(p, [], None, None)):  # these called soundfile directly
        with pytest.raises(PreconditionFailedError) as refused:
            analysis(text)
        assert refused.value.code == "BAD_AUDIO"


def voice_at(path: Path, rate: int) -> Path:
    rng = np.random.default_rng(2)
    t = np.arange(6 * rate) / rate
    x = 0.2 * np.sin(2 * np.pi * 200 * t) * (np.sin(2 * np.pi * 0.5 * t) > 0) + 1e-3 * rng.standard_normal(len(t))
    sf.write(path, x, rate, subtype="FLOAT")
    return path


@pytest.mark.parametrize(("rate", "missing"), [(8000, {"sibilance"}), (6000, {"sibilance", "clicks"})])
def test_voice_diagnostics_at_low_rates(tmp_path: Path, rate: int, missing: set[str]) -> None:
    path = voice_at(tmp_path / f"v{rate}.wav", rate)
    speech = detect_speech(path)
    found = diagnose(path, [(r.start, r.end) for r in speech.regions], speech.noise_floor_db, speech.speech_level_db)
    absent = {f.problem for f in found.findings if f.measures.get("measurable") == "no"}
    assert absent == missing
    spectrum = next(f for f in found.findings if f.problem == "spectrum")
    assert spectrum.measures["sibilance_db"] is None  # 4 kHz and up: above Nyquist at 8 kHz
    assert spectrum.measures["air_dbfs"] is None


def tone(channels: int, rate: int = 48000) -> npt.NDArray[np.float64]:
    x = 0.1 * np.sin(2 * np.pi * 1000 * np.arange(4 * rate) / rate)
    return np.column_stack([x] * channels)


@pytest.mark.parametrize(("channels", "weight"), [(1, 1.0), (3, 3.0), (4, 4.0), (5, 5.82), (6, 5.82), (7, 7.0)])
def test_channel_weights_by_layout(tmp_path: Path, channels: int, weight: float) -> None:
    """The same tone on every channel: 5.1 weights for six channels, 5.0 for five, 1.0 each otherwise (A-10)."""
    one = tmp_path / "mono.wav"
    sf.write(one, tone(1), 48000, subtype="FLOAT")
    many = tmp_path / f"c{channels}.wav"
    sf.write(many, tone(channels), 48000, subtype="FLOAT")
    mono, wide = measure_loudness(one).integrated_lufs, measure_loudness(many).integrated_lufs
    assert mono is not None
    assert wide is not None
    assert wide - mono == pytest.approx(10 * math.log10(weight), abs=0.02)


@pytest.mark.parametrize("lfe", [False, True])
def test_tech3341_case_6_surround(tmp_path: Path, lfe: bool) -> None:
    """1 kHz sines: L and R at -28 dBFS, C at -24, Ls and Rs at -30: integrated -23.0 LUFS (5.0, and 5.1 with
    a silent LFE). From the channel powers: (2 x 10^-2.8 + 10^-2.4 + 2 x 1.41 x 10^-3) / 2 is -23.02 LUFS."""
    rate = 48000
    t = np.arange(20 * rate) / rate

    def at(dbfs: float) -> npt.NDArray[np.float64]:
        return np.asarray(10 ** (dbfs / 20) * np.sin(2 * np.pi * 1000 * t), dtype=np.float64)

    columns = [at(-28), at(-28), at(-24), *([np.zeros(len(t))] if lfe else []), at(-30), at(-30)]
    path = tmp_path / "surround.wav"
    sf.write(path, np.column_stack(columns), rate, subtype="FLOAT")
    assert measure_loudness(path).integrated_lufs == pytest.approx(-23.0, abs=0.1)


def test_frames_are_exact_and_the_framer_keeps_the_rest(tmp_path: Path) -> None:
    frames = Frames.of(11025, 0.01)
    exact = 110 / 11025
    assert (frames.size, frames.seconds, frames.time(100), frames.index(0.9977)) == (110, exact, 100 * exact, 100)
    framer = Framer(4)
    assert framer.cut(np.arange(6.0)).shape == (1, 4)
    assert framer.cut(np.arange(3.0)).shape == (1, 4)
    assert list(framer.rest()) == [2.0]
    assert framer.count == 2
    assert Framer(3).rest().size == 0
    path = tmp_path / "short.wav"
    sf.write(path, np.zeros((25, 2)), 1000, subtype="FLOAT")
    info, tens, framer2, cut = iter_frames(path, 0.01)
    shapes = [rows.shape for rows in cut]
    assert (info.channels, tens.size, shapes, framer2.rest().shape) == (2, 10, [(2, 10, 2)], (5, 2))
