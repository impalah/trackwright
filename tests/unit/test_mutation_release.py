"""Tests for mutants that earlier runs had counted as killed (TW-1724): parallel workers raced to clean pytest's
temporary folder, and the warning failed whichever test was running."""

from __future__ import annotations

import json
import shutil
import subprocess
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from tests.support import make_service
from trackwright.analysis.cache import AnalysisCache
from trackwright.core.final_checking import _reserve_report
from trackwright.core.policy import WritePolicy
from trackwright.core.render_specs import parse_bed, parse_clip
from trackwright.core.service import CubaseService
from trackwright.errors import PreconditionFailedError, TrackwrightError
from trackwright.fake import FakeCubase
from trackwright.fake.model import PLUGINS
from trackwright.library import licence_of
from trackwright.profiles import builtin_delivery

RATE = 48_000
STUDIO_EQ = "946051208E29496E804F64A825C8A047"


def tone(path: Path, seconds: float) -> Path:
    t = np.arange(int(seconds * RATE)) / RATE
    sf.write(path, (0.25 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32), RATE, subtype="FLOAT")
    return path


def analyzer(fake: FakeCubase, **policy: object) -> CubaseService:
    return CubaseService(fake, WritePolicy(analysis=True, **policy))  # type: ignore[arg-type]


def test_two_reports_in_the_same_second_get_two_names(tmp_path: Path) -> None:
    """Without the clock: the second reservation of one name takes ``-2`` (TW-1707)."""
    first = _reserve_report(tmp_path, "qc-x")
    second = _reserve_report(tmp_path, "qc-x")
    assert [p.name for p in first] == ["qc-x.json", "qc-x.md"]
    assert [p.name for p in second] == ["qc-x-2.json", "qc-x-2.md"]


def test_too_long_is_refused_before_hashing(fake: FakeCubase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_hashing(_path: Path) -> str:
        raise AssertionError("a file over the limit was hashed")

    monkeypatch.setattr("trackwright.analysis.cache._sha256", no_hashing)
    with pytest.raises(PreconditionFailedError) as long:
        analyzer(fake, analysis_max_seconds=1.0).measure_loudness(str(tone(tmp_path / "a.wav", 2.0)))
    assert long.value.code == "TOO_LONG"


@pytest.mark.skipif(shutil.which("afconvert") is None, reason="macOS afconvert not available")
def test_aac_is_measured_through_the_cache_path(fake: FakeCubase, tmp_path: Path) -> None:
    """soundfile cannot probe AAC (BAD_AUDIO): the length is checked after decoding instead."""
    aac = tmp_path / "a.m4a"
    wav = tone(tmp_path / "a.wav", 2.0)
    subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", str(wav), str(aac)], check=True, capture_output=True)
    out = analyzer(fake).measure_loudness(str(aac))
    assert out.seconds == pytest.approx(2.0, abs=0.1)
    assert "decoded with afconvert" in out.notes


def test_the_cache_file_is_indented_json(tmp_path: Path) -> None:
    cache = AnalysisCache(tmp_path, writable=True)
    payload: dict[str, Any] = {"a": [1, 2], "b": {"c": 3}}
    stored = cache.put("k", payload)
    assert stored is not None
    files = [p for p in tmp_path.rglob("*.json") if p.name != "hashes.json"]
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert text == json.dumps(json.loads(text), indent=1) + "\n"  # one-space indent, a final newline


def test_a_plugin_on_the_second_catalog_page_is_found(fake: FakeCubase, monkeypatch: pytest.MonkeyPatch) -> None:

    filler = [{**PLUGINS[0], "name": f"Filler {i}", "uid": f"{i:032X}"} for i in range(45)]
    monkeypatch.setattr("trackwright.fake.reads.PLUGINS", (*filler, *PLUGINS))
    svc = make_service(fake)
    plan = svc.insert_plugin("POC-TEST", 1, STUDIO_EQ)
    assert plan.plugin_name == "StudioEQ"


def test_the_cursor_without_a_bars_display(fake: FakeCubase, monkeypatch: pytest.MonkeyPatch) -> None:
    svc = make_service(fake)
    real = svc.call

    def no_locator(op: str, params: Any = None) -> Any:
        out = real(op, params)
        return {**out, "primary": {"locator": None}} if op == "transport.get" else out

    monkeypatch.setattr(svc, "call", no_locator)
    assert svc.cursor_bars() == ""


def test_a_read_only_tool_that_writes_says_what_it_tried(fake: FakeCubase) -> None:
    svc = make_service(fake)
    with svc.cubase.reading(), pytest.raises(TrackwrightError) as caught:
        svc.call("transport.setTempo", {"bpm": 90})
    assert str(caught.value).endswith("a read-only tool tried to write (transport.setTempo)")
    assert caught.value.details == {"op": "transport.setTempo"}


def test_invalid_clip_and_bed_say_why() -> None:
    with pytest.raises(PreconditionFailedError) as clip:
        parse_clip({"gain_db": "loud"})
    assert set(clip.value.details) == {"reason"}
    assert "gain_db" in clip.value.details["reason"]
    with pytest.raises(PreconditionFailedError) as bed:
        parse_bed({"loop_start": "x"})
    assert set(bed.value.details) == {"reason"}


def test_a_library_sound_without_its_sidecar(tmp_path: Path) -> None:
    sound = tone(tmp_path / "s.wav", 0.1)
    with pytest.raises(PreconditionFailedError) as missing:
        licence_of(sound)
    assert missing.value.code == "NO_LICENCE"
    assert missing.value.details == {"sidecar": str(tmp_path / "s.wav.toml")}


def test_a_report_never_takes_the_name_of_a_lone_markdown_file(tmp_path: Path) -> None:
    (tmp_path / "qc-x.md").write_text("kept", encoding="utf-8")
    json_path, md_path = _reserve_report(tmp_path, "qc-x")
    assert (json_path.name, md_path.name) == ("qc-x-2.json", "qc-x-2.md")
    assert json_path.stat().st_mode & 0o111 == 0  # a report is not executable


def test_lengths_are_rounded_to_a_tenth_of_a_millisecond(fake: FakeCubase, tmp_path: Path) -> None:
    path = tmp_path / "a.wav"
    sf.write(path, np.zeros(int(2.5 * RATE) + 1, dtype=np.float32), RATE, subtype="FLOAT")  # 2.50002 s
    assert analyzer(fake).analyze_audio(str(path)).seconds == 2.5
    assert analyzer(fake).detect_speech(str(path)).seconds == 2.5


def test_the_delivery_profiles_are_read_by_their_exact_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever the disk: macOS volumes are usually case-insensitive, and some are not."""
    real, asked = resources.files("trackwright"), []

    class Folder:
        def joinpath(self, name: str) -> Any:
            asked.append(name)
            return real.joinpath("delivery.toml")

    monkeypatch.setattr("trackwright.profiles.resources.files", lambda _package: Folder())
    assert builtin_delivery()
    assert asked == ["delivery.toml"]
