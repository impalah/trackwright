"""TW-1717: music analysis within a memory budget, with the same tempo and loops as before."""

from __future__ import annotations

import tracemalloc
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from scipy import signal

from tests.unit.test_music_tw1617 import RATE, pattern, song
from trackwright.analysis import music
from trackwright.analysis.frames import probe, read_mono
from trackwright.analysis.music import analyze, features, find_loops
from trackwright.core.policy import WritePolicy
from trackwright.core.service import CubaseService
from trackwright.fake import FakeCubase

MINUTES = 20


def long_stereo(path: Path, minutes: int) -> Path:
    """``minutes`` of the 120 BPM pattern, stereo, 16-bit, written a pattern at a time."""
    one = 0.5 * pattern(120.0)
    left = minutes * 60 * RATE
    with sf.SoundFile(path, "w", RATE, 2, subtype="PCM_16") as out:
        while left > 0:
            part = one[: min(len(one), left)]
            out.write(np.column_stack([part, part]))
            left -= len(part)
    return path


def test_twenty_minutes_of_stereo_within_a_few_hundred_mb(tmp_path: Path, fake: FakeCubase) -> None:
    path = long_stereo(tmp_path / "long.wav", MINUTES)
    svc = CubaseService(fake, WritePolicy(analysis=True))
    tracemalloc.start()
    try:
        out = svc.music_analysis(str(path))
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    mono_bytes = MINUTES * 60 * RATE * 4  # the music itself, one float32 channel: 230 MB
    assert peak < mono_bytes + 200e6  # before TW-1717: 1.86 GB traced for 10 minutes, twice that for 20
    assert out.bpm == pytest.approx(120.0, abs=0.5)
    assert out.loops
    assert out.loops[0].bars is not None
    assert out.loops[0].bars % 4 == 0  # whole patterns


@pytest.mark.parametrize("bpm", [97.0, 120.0])
def test_float32_mono_gives_the_same_tempo_and_loops(tmp_path: Path, bpm: float) -> None:
    x = song(bpm)
    path = tmp_path / "song.wav"
    sf.write(path, np.column_stack([x, x]), RATE, subtype="FLOAT")
    narrow = analyze(read_mono(path, probe(path)), RATE)
    wide = analyze(np.column_stack([x, x]), RATE)
    assert narrow.tempo == wide.tempo
    assert narrow.ending == wide.ending
    assert [(lp.start, lp.bars) for lp in narrow.loops] == [(lp.start, lp.bars) for lp in wide.loops]
    assert all(abs(a.end - b.end) <= 2 / RATE for a, b in zip(narrow.loops, wide.loops, strict=True))


def test_features_in_chunks_equal_the_whole_spectrogram(monkeypatch: pytest.MonkeyPatch) -> None:
    x = song(120.0)
    whole = features(x, RATE)
    monkeypatch.setattr(music, "CHUNK_FRAMES", 37)  # many chunk edges, none on a frame boundary of interest
    chunked = features(x, RATE)
    assert np.allclose(chunked.onset, whole.onset)
    assert np.allclose(chunked.timbre, whole.timbre)
    assert np.allclose(chunked.harmony, whole.harmony)
    assert len(features(np.zeros(100), RATE)) == 0


def test_the_local_envelope_is_the_whole_files() -> None:
    x = song(120.0)
    envelope = np.abs(signal.hilbert(x))
    envelope = signal.sosfiltfilt(signal.butter(2, 40, fs=RATE, output="sos"), envelope)
    lo, hi = 10 * RATE, 12 * RATE
    local = music._envelope(x, RATE, lo, hi)
    assert np.allclose(local, envelope[lo:hi], rtol=1e-3, atol=1e-4 * np.max(envelope))


def test_duplicates_are_dropped_before_refining(monkeypatch: pytest.MonkeyPatch) -> None:
    x = song(120.0)
    calls: list[float] = []
    refine = music.refine_end

    def counted(*args: float) -> float:
        calls.append(args[-1])
        return refine(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(music, "refine_end", counted)
    tempo = music.estimate_tempo(x, RATE)
    loops = find_loops(x, RATE, tempo, top=3)
    assert len(loops) == 3
    assert len(calls) == 3  # one refinement per loop returned, none for the candidates dropped
