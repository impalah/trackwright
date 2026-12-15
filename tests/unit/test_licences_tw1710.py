"""TW-1710: licences that hold: strict sidecars, library renders that carry their licence, honest credits."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.test_library_tw1620 import MARCH, WHOOSH, sound
from trackwright.core.policy import WritePolicy
from trackwright.core.service import CubaseService
from trackwright.errors import PreconditionFailedError
from trackwright.fake import FakeCubase, FakeExports
from trackwright.library import scan, sidecar_path
from trackwright.renders import load_provenance
from trackwright.workspace import Workspace


class Launcher:
    def __init__(self, folders: list[str]) -> None:
        self.folders = folders

    def project_folders(self) -> list[str]:
        return self.folders


@pytest.fixture
def library(tmp_path: Path) -> Path:
    root = tmp_path / "library"
    sound(root / "fx" / "whoosh.wav", 1.0, WHOOSH)
    sound(root / "music" / "march.wav", 3.0, MARCH)
    sound(root / "fx" / "bare.wav", 1.0, None)
    return root


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "X0001.test"
    folder.mkdir()
    Workspace(folder).create()
    return folder


@pytest.fixture
def svc(fake: FakeCubase, project: Path, library: Path) -> CubaseService:
    return CubaseService(
        fake, WritePolicy(enabled=True, analysis=True, workspace=True), sleep=lambda _s: None, settle_timeout=0.0,
        launcher=Launcher([str(project)]),  # type: ignore[arg-type]
        exports=FakeExports(),  # type: ignore[arg-type]
        library_folders=[library],
    )  # fmt: skip


@pytest.mark.parametrize(
    ("line", "field"),
    [('license = "   "', "license"), ('license = " N/A "', "license"), ('license = "n.a."', "license"),
     ('license = "TBD"', "license"), ('title = " "', "title")],
)  # fmt: skip
def test_blank_and_placeholder_sidecars_are_refused(tmp_path: Path, line: str, field: str) -> None:
    base = {"title": 'title = "A"', "license": 'license = "CC0"'}
    base[field] = line
    sound(tmp_path / "lib" / "a.wav", 0.1, f'{base["title"]}\nkind = "effect"\n{base["license"]}\n')
    items, problems = scan([tmp_path / "lib"])
    assert items == []
    assert list(problems.invalid) == [sidecar_path(tmp_path / "lib" / "a.wav")]


def test_text_is_stripped(tmp_path: Path) -> None:
    sound(tmp_path / "lib" / "a.wav", 0.1, 'title = "  Door  "\nkind = "effect"\nlicense = " CC0 "\n')
    items, _ = scan([tmp_path / "lib"])
    assert (items[0].sidecar.title, items[0].sidecar.license) == ("Door", "CC0")


def test_hidden_folders_and_links_out_are_not_offered(tmp_path: Path) -> None:
    root = tmp_path / "lib"
    sound(root / ".trash" / "old.wav", 0.1, WHOOSH)
    outside = sound(tmp_path / "elsewhere" / "x.wav", 0.1, WHOOSH)
    (root / "fx").mkdir(parents=True)
    (root / "fx" / "x.wav").symlink_to(outside)
    (root / "fx" / "x.wav.toml").symlink_to(sidecar_path(outside))
    inside = sound(root / "real" / "y.wav", 0.1, WHOOSH)
    (root / "fx" / "y.wav").symlink_to(inside)  # a link that stays inside is fine
    sidecar_path(root / "fx" / "y.wav").write_text(WHOOSH, encoding="utf-8")
    items, _ = scan([root])
    assert sorted(str(i.path.relative_to(root)) for i in items) == ["fx/y.wav", "real/y.wav"]


def test_a_library_clip_carries_its_licence(svc: CubaseService, library: Path) -> None:
    out = svc.render(file=str(library / "fx" / "whoosh.wav"), process="clip", clip={}, skill="s", dry_run=False)
    assert out.render is not None
    licence = load_provenance(Path(out.render.file)).licence
    assert licence is not None
    assert (licence.title, licence.license, licence.confirmed_by_user) == ("Whoosh", "CC0", None)
    assert licence.sidecar_sha256 is not None
    assert len(licence.sidecar_sha256) == 64


def test_an_unlicensed_library_file_is_refused_unless_confirmed(svc: CubaseService, library: Path) -> None:
    bare = library / "fx" / "bare.wav"
    with pytest.raises(PreconditionFailedError) as refused:
        svc.render(file=str(bare), process="clip", clip={}, skill="s")
    assert refused.value.code == "NO_LICENCE"
    out = svc.render(file=str(bare), process="clip", clip={"licence_confirmed": "CC-BY-4.0 (user)"}, skill="s",
                     dry_run=False)  # fmt: skip
    assert out.render is not None
    licence = load_provenance(Path(out.render.file)).licence
    assert licence is not None
    assert (licence.license, licence.confirmed_by_user, licence.sidecar) == (
        "CC-BY-4.0 (user)",
        "CC-BY-4.0 (user)",
        None,
    )


def test_files_outside_the_library_carry_no_licence(svc: CubaseService, project: Path) -> None:
    own = sound(project / "Mixdown" / "own.wav", 1.0, None)
    out = svc.render(file=str(own), process="clip", clip={}, skill="s", dry_run=False)
    assert out.render is not None
    assert load_provenance(Path(out.render.file)).licence is None


def test_credits_come_from_the_provenance(svc: CubaseService, library: Path, tmp_path: Path) -> None:
    """Two sounds both titled "Whoosh" keep both credits; what the skill recorded loses to the provenance."""
    other = sound(tmp_path / "library" / "fx2" / "whoosh.wav", 1.0, WHOOSH.replace("CC0", "Storyblocks"))
    for source in (library / "fx" / "whoosh.wav", other):
        out = svc.render(file=str(source), process="clip", clip={}, skill="s", dry_run=False)
        assert out.render is not None
        svc.workspace("record", kind="render", key=f"renders/{Path(out.render.file).name}", skill="s", run="r",
                      details={"title": "Whoosh", "license": "made up", "at": 1.0}, dry_run=False)  # fmt: skip
    gathered = svc.workspace("credits").credits
    assert sorted(c["license"] for c in gathered) == ["CC0", "Storyblocks"]
