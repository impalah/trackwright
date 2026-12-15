"""TW-1708: renders and previews are never written over a file, never left without provenance, and their
problems carry codes."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from tests.unit.test_render_tw1606 import RATE, make, rendered
from trackwright import renders
from trackwright.errors import PreconditionFailedError
from trackwright.fake import FakeCubase, FakeExports
from trackwright.renders import (
    Provenance,
    gain,
    load_provenance,
    mix_range,
    problems,
    provenance_path,
    range_level_db,
    render_file,
    write_audio,
    write_provenance,
)


def test_publish_never_replaces(tmp_path: Path) -> None:
    target = tmp_path / "x.wav"
    target.write_bytes(b"the user's file")
    written = write_audio(target, np.zeros((10, 1)), RATE)
    assert written == tmp_path / "x-2.wav"
    assert target.read_bytes() == b"the user's file"
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []  # no temporary left


def test_a_target_that_appears_meanwhile_is_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The name was chosen at planning time; another writer took it before the render finished."""
    source = tmp_path / "in.wav"
    sf.write(source, np.zeros((100, 2)), RATE, subtype="FLOAT")
    target = tmp_path / "out.wav"
    real = renders.publish

    def late(tmp: Path, wanted: Path) -> Path:
        wanted.write_bytes(b"someone else's")
        return real(tmp, wanted)

    monkeypatch.setattr(renders, "publish", late)
    _info, _peak, written = render_file(source, target, gain(0))
    assert written.name == "out-2.wav"
    assert target.read_bytes() == b"someone else's"


def test_temporary_files_are_made_in_the_destination(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folders: list[Any] = []
    real = tempfile.mkstemp

    def spy(*args: Any, **kwargs: Any) -> tuple[int, str]:
        folders.append(kwargs.get("dir"))
        return real(*args, **kwargs)

    monkeypatch.setattr("trackwright.renders.tempfile.mkstemp", spy)
    write_audio(tmp_path / "a.wav", np.zeros((10, 1)), RATE)
    assert folders == [tmp_path]


def test_an_existing_provenance_is_never_replaced(tmp_path: Path) -> None:
    render = tmp_path / "a.wav"
    provenance_path(render).write_text("{}", encoding="utf-8")
    with pytest.raises(PreconditionFailedError) as refused:
        write_provenance(render, Provenance.model_construct())
    assert refused.value.code == "BAD_WORKSPACE"
    assert provenance_path(render).read_text(encoding="utf-8") == "{}"


def test_two_renders_with_the_same_name(fake: FakeCubase, project: Path, export: Path) -> None:
    svc = make(fake, project)
    first = svc.render(file=str(export), name="same", dry_run=False).render
    second = svc.render(file=str(export), name="same", dry_run=False).render
    assert first is not None
    assert second is not None
    assert (Path(first.file).name, Path(second.file).name) == ("same.wav", "same-2.wav")
    assert load_provenance(Path(second.file)).file == "same-2.wav"


def test_a_failed_provenance_leaves_no_render(
    fake: FakeCubase, project: Path, export: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = make(fake, project)

    def broken(render: Path, provenance: Provenance) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr("trackwright.core.rendering.write_provenance", broken)
    with pytest.raises(OSError, match="disk full"):
        svc.render(file=str(export), name="lost", dry_run=False)
    assert list((project / "Trackwright" / "renders").iterdir()) == []


def test_a_failed_audio_write_leaves_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("trackwright.renders.sf.write", broken)
    with pytest.raises(OSError, match="disk full"):
        write_audio(tmp_path / "a.wav", np.zeros((10, 1)), RATE)
    assert list(tmp_path.iterdir()) == []


def test_a_renamed_render_is_refused(fake: FakeCubase, project: Path, export: Path, exports: FakeExports) -> None:
    svc = make(fake, project, exports)
    render = rendered(svc, export, exports)
    renamed = render.with_name("other.wav")
    render.rename(renamed)
    provenance_path(render).rename(provenance_path(renamed))
    assert [p.code for p in problems(renamed, load_provenance(renamed))] == ["NAME_MISMATCH"]
    with pytest.raises(PreconditionFailedError) as refused:
        svc._check_render(renamed, load_provenance(renamed), 40.0, "uid:other", [])
    assert refused.value.details["codes"] == ["NAME_MISMATCH"]


def test_a_gone_source_named_like_a_problem_is_only_a_note(
    fake: FakeCubase, project: Path, exports: FakeExports
) -> None:
    """The import guard used to look for words such as "names" in the messages."""
    source = project / "Mixdown" / "names-after it was rendered.wav"
    sf.write(source, np.full((RATE, 2), 0.1), RATE, subtype="FLOAT")
    svc = make(fake, project, exports)
    render = rendered(svc, source, exports)
    source.unlink()
    notes: list[str] = []
    svc._check_render(render, load_provenance(render), 40.0, "uid:other", notes)
    assert any("is gone" in n for n in notes)


def test_mix_range_refuses_mixed_rates(tmp_path: Path) -> None:
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    sf.write(a, np.zeros((RATE, 1)), RATE, subtype="FLOAT")
    sf.write(b, np.zeros((44100, 1)), 44100, subtype="FLOAT")
    with pytest.raises(PreconditionFailedError) as refused:
        mix_range([(a, 0.0, 0.0), (b, 0.0, 0.0)], 0.0, 0.5)
    assert refused.value.code == "BAD_AUDIO"


def test_mix_range_places_and_widens(tmp_path: Path) -> None:
    mono, stereo = tmp_path / "m.wav", tmp_path / "s.wav"
    sf.write(mono, np.full((RATE, 1), 0.5), RATE, subtype="FLOAT")
    sf.write(stereo, np.zeros((RATE, 2)), RATE, subtype="FLOAT")
    mixed, rate = mix_range([(mono, 1.0, 0.0), (stereo, 0.0, 0.0)], 0.5, 2.5)
    assert (rate, mixed.shape) == (RATE, (2 * RATE, 2))
    assert float(np.abs(mixed[: RATE // 2]).max()) == 0.0  # before the mono file starts
    assert np.allclose(mixed[RATE // 2 : RATE // 2 + 10], 0.5)  # on both channels
    assert range_level_db(mono, 10.0, 0.0, 1.0) is None  # no audio there
    assert range_level_db(mono, 0.0, 0.0, 1.0) == pytest.approx(-6.0, abs=0.1)
    assert range_level_db(mono, 0.0, 0.0, 0.0) is None  # an empty range


@pytest.fixture
def project(tmp_path: Path) -> Path:
    from trackwright.workspace import Workspace

    folder = tmp_path / "X0001.test"
    (folder / "Mixdown").mkdir(parents=True)
    Workspace(folder).create()
    return folder


@pytest.fixture
def export(project: Path) -> Path:
    t = np.arange(2 * RATE) / RATE
    tone = 0.25 * np.sin(2 * np.pi * 1000 * t)
    path = project / "Mixdown" / "voice.wav"
    sf.write(path, np.column_stack([tone, tone]), RATE, subtype="FLOAT")
    return path


@pytest.fixture
def exports() -> FakeExports:
    return FakeExports()
