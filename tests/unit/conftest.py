from __future__ import annotations

from pathlib import Path

import pytest

from trackwright.core.policy import WritePolicy
from trackwright.core.service import CubaseService
from trackwright.fake import FakeCubase
from trackwright.workspace import Workspace


@pytest.fixture
def service(fake: FakeCubase) -> CubaseService:
    """Service over the simulator with writes enabled and no waiting."""
    return CubaseService(fake, WritePolicy(enabled=True), sleep=lambda _s: None, settle_timeout=0.0)


@pytest.fixture
def readonly(fake: FakeCubase) -> CubaseService:
    """Service with the default policy (writes disabled)."""
    return CubaseService(fake, WritePolicy(), sleep=lambda _s: None, settle_timeout=0.0)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A project folder ``E0001`` with ``Mixdown/`` and its ``Trackwright/`` workspace (TW-1721, T-13)."""
    folder = tmp_path / "E0001"
    (folder / "Mixdown").mkdir(parents=True)
    Workspace(folder).create()
    return folder
