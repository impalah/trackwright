"""TW-1713: the analysis cache follows the algorithms: versions, every criterion in the key, no stale store."""

from __future__ import annotations

import hashlib
import json
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_analysis_cache_tw1608 import make, write_speechlike
from trackwright.analysis import cache as cache_module
from trackwright.analysis.cache import ANALYSIS_SOURCES, ANALYSIS_VERSIONS
from trackwright.fake import FakeCubase
from trackwright.workspace import Workspace

RECORDED = Path(__file__).with_name("analysis_versions.json")


def sources_sha256(kind: str) -> str:
    root = resources.files("trackwright.analysis")
    digest = hashlib.sha256()
    for name in ANALYSIS_SOURCES[kind]:
        digest.update(root.joinpath(name).read_bytes())
    return digest.hexdigest()


def test_a_changed_analysis_module_needs_a_version_bump() -> None:
    """When this fails: if the change can alter results, bump ANALYSIS_VERSIONS[kind]; then record the new
    hash and version in tests/unit/analysis_versions.json (both, in the same commit)."""
    if "mutants" in Path(cache_module.__file__).parts:  # TW-1720: mutmut rewrites every source it mutates
        pytest.skip("under mutation testing the sources are rewritten, so their hashes cannot match")
    recorded = json.loads(RECORDED.read_text(encoding="utf-8"))
    assert set(recorded) == set(ANALYSIS_VERSIONS) == set(ANALYSIS_SOURCES)
    for kind, entry in recorded.items():
        if entry["sources_sha256"] != sources_sha256(kind):
            assert entry["version"] < ANALYSIS_VERSIONS[kind], f"{kind}: its modules changed: bump its version"
            pytest.fail(f"{kind}: version bumped; record version {ANALYSIS_VERSIONS[kind]} and the new hash")
        assert entry["version"] == ANALYSIS_VERSIONS[kind], f"{kind}: record version {ANALYSIS_VERSIONS[kind]}"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "E0001"
    (folder / "Mixdown").mkdir(parents=True)
    Workspace(folder).create()
    return folder


@pytest.fixture
def export(project: Path) -> Path:
    path = project / "Mixdown" / "voice.wav"
    write_speechlike(path)
    return path


SILENCE_CHANGES = [{"min_seconds": 1.0}, {"above_floor_db": 12.0}, {"threshold_db": -50.0},
                   {"padding_seconds": 0.1}, {"merge_gap_seconds": 0.02}]  # fmt: skip
SPEECH_CHANGES = [{"on_db": 14.0}, {"off_db": 5.0}, {"hangover": 0.2}, {"merge_gap": 0.3}, {"min_region": 0.1},
                  {"faint_db": 25.0}]  # fmt: skip


@pytest.mark.parametrize("change", SILENCE_CHANGES)
def test_each_silence_criterion_misses_the_cache(fake: FakeCubase, project: Path, export: Path,
                                                  change: dict[str, Any]) -> None:  # fmt: skip
    svc = make(fake, project)
    assert svc.analyze_audio(str(export)).cache == "stored"
    assert svc.analyze_audio(str(export)).cache == "hit"
    assert svc.analyze_audio(str(export), **change).cache == "stored"


@pytest.mark.parametrize("change", SPEECH_CHANGES)
def test_each_speech_criterion_misses_the_cache(fake: FakeCubase, project: Path, export: Path,
                                                 change: dict[str, Any]) -> None:  # fmt: skip
    svc = make(fake, project)
    assert svc.detect_speech(str(export)).cache == "stored"
    assert svc.detect_speech(str(export)).cache == "hit"
    assert svc.detect_speech(str(export), **change).cache == "stored"


def test_an_older_version_misses(
    fake: FakeCubase, project: Path, export: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = make(fake, project)
    assert svc.measure_loudness(str(export)).cache == "stored"
    monkeypatch.setitem(cache_module.ANALYSIS_VERSIONS, "loudness", ANALYSIS_VERSIONS["loudness"] + 1)
    assert svc.measure_loudness(str(export)).cache == "stored"


def test_a_file_rewritten_during_the_analysis_is_not_stored(
    fake: FakeCubase, project: Path, export: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = make(fake, project)
    real = svc._loudness

    def rewriting(path: Path) -> Any:
        out = real(path)
        write_speechlike(export, level=0.1)  # the user exports again meanwhile
        return out

    monkeypatch.setattr(svc, "_loudness", rewriting)
    assert svc.measure_loudness(str(export)).cache == "off"
    assert not list((project / "Trackwright" / "analysis").glob("loudness-*.json"))
