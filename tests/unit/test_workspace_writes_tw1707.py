"""TW-1707: one checked way into the workspace; nothing is written through a symbolic link."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from tests.unit.test_final_qc_tw1611 import episode, tone
from tests.unit.test_render_tw1606 import make
from trackwright.core.service import CubaseService
from trackwright.errors import PreconditionFailedError
from trackwright.fake import FakeCubase, FakeExports
from trackwright.workspace import SUBFOLDERS, Workspace


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "X0001.test"
    (folder / "Mixdown").mkdir(parents=True)
    Workspace(folder).create()
    return folder


@pytest.fixture
def svc(fake: FakeCubase, project: Path) -> CubaseService:
    return make(fake, project, FakeExports())


@pytest.fixture
def audio(project: Path) -> Path:
    return episode(project / "Mixdown" / "voice.wav", [tone(2, 0.1)])


def link_away(path: Path, outside: Path) -> None:
    outside.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(path)
    path.symlink_to(outside, target_is_directory=True)


def writers(svc: CubaseService, audio: Path) -> dict[str, object]:
    return {
        "renders": lambda: svc.render(file=str(audio), start="0", skill="t", dry_run=False),
        "previews": lambda: svc.preview(
            sources=[{"file": str(audio), "start": "0"}], start="0", end="1", dry_run=False
        ),
        "analysis": lambda: svc.analyze_audio(str(audio)),
        "reports": lambda: svc.final_qc(str(audio), report=True),
    }


@pytest.mark.parametrize("sub", SUBFOLDERS)
def test_a_linked_subfolder_is_refused(
    svc: CubaseService, project: Path, audio: Path, tmp_path: Path, sub: str
) -> None:
    outside = tmp_path / "elsewhere"
    link_away(project / "Trackwright" / sub, outside)
    with pytest.raises(PreconditionFailedError) as refused:
        writers(svc, audio)[sub]()  # type: ignore[operator]
    assert refused.value.code == "BAD_WORKSPACE"
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("sub", ["renders", "previews", "reports"])
def test_a_linked_workspace_is_refused(
    svc: CubaseService, project: Path, audio: Path, tmp_path: Path, sub: str
) -> None:
    outside = tmp_path / "elsewhere"
    shutil.copytree(project / "Trackwright", outside)
    link_away(project / "Trackwright", outside)
    with pytest.raises(PreconditionFailedError) as refused:
        writers(svc, audio)[sub]()  # type: ignore[operator]
    assert refused.value.code == "NO_WORKSPACE"
    assert all(not any(d.iterdir()) for d in outside.iterdir() if d.is_dir())


def test_analysis_with_a_linked_workspace_uses_no_cache(
    svc: CubaseService, project: Path, audio: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "elsewhere"
    shutil.copytree(project / "Trackwright", outside)
    link_away(project / "Trackwright", outside)
    svc.analyze_audio(str(audio))
    assert list((outside / "analysis").iterdir()) == []


def test_unknown_subfolder(project: Path) -> None:
    with pytest.raises(PreconditionFailedError) as refused:
        Workspace(project).subfolder("..")
    assert refused.value.code == "BAD_REQUEST"


def test_reports_are_never_replaced(svc: CubaseService, project: Path) -> None:
    path = episode(project / "Mixdown" / "r.wav", [tone(10, 0.1)])
    first = svc.final_qc(str(path), report=True).report
    second = svc.final_qc(str(path), report=True).report
    assert len(set(first) | set(second)) == 4  # same second: the second report takes the next name
    assert all(Path(p).stat().st_size > 0 for p in first + second)


def test_keys_outside_the_workspace_are_ignored(svc: CubaseService, project: Path) -> None:
    state = {"version": 1, "items": [
        {"kind": "render", "key": key, "skill": "podcast-sound-effects", "run": "r", "updated": "2026-12-15T00:00:00Z",
         "details": {"position": 1.0, "audible_seconds": 1.0}}
        for key in ("/etc/hosts", "../../outside.wav")
    ]}  # fmt: skip
    (project / "Trackwright" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    assert svc._earlier_effects(0.0, 10.0) == []


def test_files_that_are_not_utf8(project: Path) -> None:
    space = Workspace(project)
    (space.path / "profile.toml").write_bytes(b"show = '\xff\xfe'\n")
    with pytest.raises(PreconditionFailedError) as bad:
        space.load_profile()
    assert bad.value.code == "BAD_WORKSPACE"
    (space.path / "state.json").write_bytes(b"\xff\xfe{}")
    with pytest.raises(PreconditionFailedError) as broken:
        space.load_state()
    assert broken.value.code == "BAD_WORKSPACE"


def test_a_show_profile_that_is_not_utf8(svc: CubaseService) -> None:
    shows = svc.shows_dir()
    shows.mkdir(parents=True, exist_ok=True)
    (shows / "bad.toml").write_bytes(b"name = '\xff'\n")
    with pytest.raises(PreconditionFailedError) as bad:
        svc.profile("resolve", show="bad")
    assert bad.value.code == "BAD_PROFILE"
