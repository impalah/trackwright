"""TW-1712: protected ranges and profiles enforced by the server, not only by the skills."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from tests.unit.test_ducking_render_tw1614 import RATE, SPEECH, Launcher
from trackwright.core.policy import WritePolicy
from trackwright.core.service import CubaseService
from trackwright.errors import PreconditionFailedError
from trackwright.fake import FakeCubase, FakeExports
from trackwright.workspace import Workspace


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "E0001"
    (folder / "Mixdown").mkdir(parents=True)
    Workspace(folder).create()
    return folder


@pytest.fixture
def voice(project: Path) -> Path:
    rng = np.random.default_rng(7)
    signal = 0.001 * rng.standard_normal(30 * RATE)
    t = np.arange(30 * RATE) / RATE
    for start, end in SPEECH:
        inside = (t >= start) & (t < end)
        signal[inside] += 0.3 * np.sin(2 * np.pi * 300 * t[inside])
    path = project / "Mixdown" / "voices.wav"
    sf.write(path, np.column_stack([signal, signal]), RATE, subtype="FLOAT")
    return path


@pytest.fixture
def music(project: Path) -> Path:
    t = np.arange(30 * RATE) / RATE
    tone = 0.2 * np.sin(2 * np.pi * 220 * t)
    path = project / "Mixdown" / "music.wav"
    sf.write(path, np.column_stack([tone, tone]), RATE, subtype="FLOAT")
    return path


def make(fake: FakeCubase, project: Path, tmp_path: Path, *, folders: list[str] | None = None) -> CubaseService:
    return CubaseService(
        fake, WritePolicy(enabled=True, analysis=True, workspace=True), sleep=lambda _s: None, settle_timeout=0.0,
        launcher=Launcher([str(project)] if folders is None else folders),  # type: ignore[arg-type]
        exports=FakeExports(),  # type: ignore[arg-type]
        shows_dir=tmp_path / "shows",
    )  # fmt: skip


@pytest.fixture
def svc(fake: FakeCubase, project: Path, tmp_path: Path) -> CubaseService:
    service = make(fake, project, tmp_path)
    service.profile("write_episode", data={"protected": [{"start": 10, "end": 20, "note": "sponsor read"}]},
                    dry_run=False)  # fmt: skip
    return service


def test_an_edit_inside_a_protected_range_is_refused(svc: CubaseService) -> None:
    with pytest.raises(PreconditionFailedError) as refused:
        svc.edit_range("15", "16", "delete")  # even the dry run
    assert (refused.value.code, refused.value.details["protected"]) == ("PROTECTED_RANGE", [[10.0, 20.0]])
    assert "sponsor read" in str(refused.value)
    agreed = svc.edit_range("15", "16", "delete", allow_protected=True)
    assert any("allow_protected" in n for n in agreed.notes)
    assert svc.edit_range("30", "31", "delete").dry_run  # outside: no question


def test_renders_over_a_protected_range(svc: CubaseService, music: Path) -> None:
    with pytest.raises(PreconditionFailedError) as refused:
        svc.render(file=str(music), start="0", process="gain", gain_db=-3)  # 30 s from 0: covers 10-20
    assert refused.value.code == "PROTECTED_RANGE"
    later = svc.render(file=str(music), start="25", process="gain", gain_db=-3)
    assert later.status == "planned"
    agreed = svc.render(file=str(music), start="0", process="gain", gain_db=-3, allow_protected=True)
    assert any("allow_protected" in n for n in agreed.notes)


def test_the_level_object_belongs_to_its_file(fake: FakeCubase, project: Path, tmp_path: Path, voice: Path,
                                              music: Path) -> None:  # fmt: skip
    svc = make(fake, project, tmp_path)
    level = svc.leveling_plan([{"file": str(voice), "start": 40.0}]).voices[0].level
    assert level["voice_start"] == 40.0
    assert level["voice_sha256"] == hashlib.sha256(voice.read_bytes()).hexdigest()
    assert svc.render(file=str(voice), start="40", process="level", level=level).status == "planned"
    with pytest.raises(PreconditionFailedError) as moved:
        svc.render(file=str(voice), start="0", process="level", level=level)
    assert moved.value.code == "LEVEL_MISMATCH"
    with pytest.raises(PreconditionFailedError) as other:
        svc.render(file=str(music), start="40", process="level", level=level)
    assert other.value.code == "LEVEL_MISMATCH"


def test_ducking_says_when_the_protected_ranges_are_unknown(fake: FakeCubase, project: Path, tmp_path: Path,
                                                            voice: Path) -> None:  # fmt: skip
    nowhere = make(fake, project, tmp_path, folders=[])
    out = nowhere.ducking_plan({"voice_file": str(voice)}, music_start="0")
    assert any("protected ranges, if any, were not kept up" in n for n in out.notes)
    known = make(fake, project, tmp_path)
    assert not any("were not kept up" in n for n in known.ducking_plan({"voice_file": str(voice)}).notes)


SOURCE = [{"url": "user", "retrieved": "2026-01-01",
           "covers": ["sample_rates", "min_bitrate_kbps", "max_bitrate_kbps", "loudness_lufs"]}]  # fmt: skip


def test_review_probe_p3(svc: CubaseService) -> None:
    """Negative sample rates, reversed bit rates and a path as show name used to be written."""
    bad_rates = {"delivery": {"profiles": {"apple": {"title": "fake", "sample_rates": [-5, 0], "sources": SOURCE}}}}
    with pytest.raises(PreconditionFailedError) as caught:
        svc.profile("write_show", show="s1", data=bad_rates, dry_run=False)
    assert caught.value.code == "BAD_PROFILE"
    reversed_rates = {"delivery": {"profiles": {"apple": {"title": "fake", "min_bitrate_kbps": 300,
                                                          "max_bitrate_kbps": 100, "sources": SOURCE}}}}  # fmt: skip
    with pytest.raises(PreconditionFailedError) as caught:
        svc.profile("write_show", show="s1", data=reversed_rates, dry_run=False)
    assert caught.value.code == "BAD_PROFILE"
    with pytest.raises(PreconditionFailedError) as caught:
        svc.profile("write_episode", data={"show": "../../etc/passwd"}, dry_run=False)
    assert caught.value.code == "BAD_PROFILE"
    own_apple = {"delivery": {"profiles": {"apple": {"title": "mine", "loudness_lufs": -18, "sources": SOURCE}}}}
    written = svc.profile("write_show", show="s1", data=own_apple, dry_run=False)
    assert any("replaces the built-in delivery profiles ['apple']" in n for n in written.notes)


def test_a_profile_changed_after_the_dry_run_is_not_overwritten(svc: CubaseService, project: Path) -> None:
    plan = svc.profile("write_episode", data={"notes": "mine"})
    assert plan.before_sha256 is not None
    (project / "Trackwright" / "profile.toml").write_text('notes = "the user edited it"\n', encoding="utf-8")
    with pytest.raises(PreconditionFailedError) as changed:
        svc.profile("write_episode", data={"notes": "mine"}, expected_before_sha256=plan.before_sha256,
                    dry_run=False)  # fmt: skip
    assert changed.value.code == "CHANGED"
    fresh = svc.profile("write_episode", data={"notes": "mine"})
    done = svc.profile("write_episode", data={"notes": "mine"}, expected_before_sha256=fresh.before_sha256,
                       dry_run=False)  # fmt: skip
    assert done.status == "written"
    new_show = svc.profile("write_show", show="fresh", data={})
    assert new_show.before_sha256 == hashlib.sha256(b"").hexdigest()
