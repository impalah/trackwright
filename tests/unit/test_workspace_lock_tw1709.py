"""TW-1709: concurrent updates of state.json and hashes.json keep every change (review probe p4)."""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from tests.unit.test_render_tw1606 import make
from trackwright.analysis.cache import AnalysisCache
from trackwright.fake import FakeCubase
from trackwright.workspace import Workspace

WORKERS = 30

CHILD = """
import sys
from pathlib import Path
from trackwright.workspace import OwnedItem, Workspace, now
space = Workspace(Path(sys.argv[1]))
for i in range(int(sys.argv[3])):
    with space.locked():
        state = space.load_state()
        state.record(OwnedItem(kind="track", key=f"{sys.argv[2]}-{i}", skill="s", run="r", updated=now()))
        space.save_state(state)
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "X0001.test"
    folder.mkdir()
    Workspace(folder).create()
    return folder


def in_threads(target: object, count: int) -> None:
    barrier = threading.Barrier(count)

    def run(i: int) -> None:
        barrier.wait()
        target(i)  # type: ignore[operator]

    threads = [threading.Thread(target=run, args=(i,)) for i in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def test_concurrent_records_keep_every_item(fake: FakeCubase, project: Path) -> None:
    svc = make(fake, project)

    def record(i: int) -> None:
        svc.workspace("record", kind="track", key=f"k{i}", skill="s", run="r", dry_run=False)

    in_threads(record, WORKERS)
    assert len(Workspace(project).load_state().items) == WORKERS


def test_two_processes_keep_every_item(project: Path) -> None:
    children = [subprocess.Popen([sys.executable, "-c", CHILD, str(project), name, "20"]) for name in ("a", "b", "c")]
    assert [child.wait(timeout=60) for child in children] == [0, 0, 0]
    assert len(Workspace(project).load_state().items) == 60


def test_concurrent_hashes_are_all_kept(project: Path) -> None:
    cache = AnalysisCache(project / "Trackwright" / "analysis", writable=True)
    files = []
    for i in range(WORKERS):
        path = project / f"f{i}.wav"
        sf.write(path, np.full((100, 1), i / 100), 8000)
        files.append(path)
    in_threads(lambda i: cache.identify(files[i]), WORKERS)
    assert len(cache._hashes()) == WORKERS


def test_without_a_workspace_nothing_is_locked(tmp_path: Path) -> None:
    space = Workspace(tmp_path)
    with space.locked():
        pass
    assert not (tmp_path / "Trackwright").exists()
