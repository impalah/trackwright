"""TW-1711: the final QC says only what it checked: no_checks, bit rates by layout, the codec of the content."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import soundfile as sf

from tests.unit.test_delivery_plan_tw1613 import make as delivery_service
from tests.unit.test_final_qc_tw1611 import episode, tone
from trackwright.core.final_checking import _Target
from trackwright.core.policy import WritePolicy
from trackwright.core.profiling import _delivery_out
from trackwright.core.service import CubaseService
from trackwright.errors import PreconditionFailedError
from trackwright.fake import FakeCubase
from trackwright.profiles import DeliveryProfile, builtin_delivery

RATE = 48000


@pytest.fixture
def plain(fake: FakeCubase) -> CubaseService:
    """No project folder, no profile: no delivery targets unless given."""
    return CubaseService(fake, WritePolicy(analysis=True), sleep=lambda _s: None, settle_timeout=0.0)


def test_no_targets_is_not_a_pass(plain: CubaseService, tmp_path: Path) -> None:
    path = episode(tmp_path / "e.wav", [tone(5, 0.1)])
    out = plain.final_qc(str(path))
    assert (out.verdict, out.checked, out.failed) == ("no_checks", 0, 0)
    assert any("not a pass" in n for n in out.notes)
    timed = plain.final_qc(str(path), expected_seconds=5.0)
    assert (timed.verdict, timed.checked) == ("pass", 1)


def test_a_wav_named_mp3_is_flagged(plain: CubaseService, tmp_path: Path) -> None:
    path = tmp_path / "e.mp3"
    sf.write(path, np.zeros((RATE, 2)), RATE, format="WAV", subtype="PCM_16")
    out = plain.final_qc(str(path), targets=["apple"])
    assert out.codec == "wav"
    extension = next(i for i in out.items if i.id == "extension")
    assert (extension.status, extension.measured, extension.expected) == ("fail", "wav content", "mp3 (.mp3)")
    assert out.verdict == "fail"
    assert next(i for i in out.items if i.id == "codec").status == "fail"  # Apple takes AAC or MP3, not WAV


def apple() -> _Target:
    return _Target("apple", _delivery_out("apple", builtin_delivery()["apple"], "built-in"))


def by_id(target: _Target) -> dict[str, tuple[str, str | None]]:
    return {i.id: (i.status, i.expected) for i in target.items}


def test_apple_bit_rates_by_layout() -> None:
    stereo = apple()
    stereo.bitrate_checks(96.0, "stereo")
    assert by_id(stereo)["min_bitrate"] == ("fail", ">= 128 kbps for stereo (-2 %)")
    mono = apple()
    mono.bitrate_checks(96.0, "mono")
    assert by_id(mono) == {"min_bitrate": ("pass", ">= 64 kbps for mono (-2 %)"),
                           "max_bitrate": ("pass", "<= 128 kbps for mono (+2 %)")}  # fmt: skip
    loud_mono = apple()
    loud_mono.bitrate_checks(192.0, "mono")
    assert by_id(loud_mono)["max_bitrate"][0] == "fail"
    other = apple()
    other.bitrate_checks(96.0, None)  # 3 or more channels: the overall range
    assert by_id(other)["min_bitrate"] == ("pass", ">= 64 kbps (-2 %)")


@pytest.mark.parametrize(
    ("kbps", "minimum", "maximum"),
    [(128 * 0.98, "pass", "pass"), (128 * 0.98 - 0.1, "fail", "pass"),
     (256 * 1.02, "pass", "pass"), (256 * 1.02 + 0.1, "pass", "fail")],
)  # fmt: skip
def test_bit_rate_boundaries(kbps: float, minimum: str, maximum: str) -> None:
    target = apple()
    target.bitrate_checks(kbps, "stereo")
    found = by_id(target)
    assert (found["min_bitrate"][0], found["max_bitrate"][0]) == (minimum, maximum)


def test_profiles_refuse_reversed_bit_rates() -> None:
    source = {"url": "user", "retrieved": "2026-12-15", "covers": ["channel_bitrates_kbps", "min_bitrate_kbps",
                                                                     "max_bitrate_kbps"]}  # fmt: skip
    with pytest.raises(ValueError, match="above its maximum"):
        DeliveryProfile.model_validate({"title": "t", "channel_bitrates_kbps": {"mono": [128, 64]},
                                        "sources": [source]})  # fmt: skip
    with pytest.raises(ValueError, match="above its maximum"):
        DeliveryProfile.model_validate({"title": "t", "min_bitrate_kbps": 300, "max_bitrate_kbps": 100,
                                        "sources": [source]})  # fmt: skip


@pytest.fixture
def master(tmp_path: Path) -> Path:
    t = np.arange(10 * RATE) / RATE
    signal = 0.05 * np.sin(2 * np.pi * 997 * t)
    path = tmp_path / "master.wav"
    sf.write(path, np.column_stack([signal, signal]), RATE, subtype="FLOAT")
    return path


def test_delivery_plan_without_an_output(fake: FakeCubase, master: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    svc = delivery_service(fake)
    real = svc.list_tracks

    def without_outputs(**kwargs: Any) -> Any:
        listed = real(**kwargs)
        listed.tracks = [t for t in listed.tracks if t.type != "OutputChannel"]
        return listed

    monkeypatch.setattr(svc, "list_tracks", without_outputs)
    with pytest.raises(PreconditionFailedError) as refused:
        svc.delivery_plan(str(master), "apple")
    assert refused.value.code == "NOT_FOUND"


@pytest.mark.parametrize("plain_db", [None, -1000.0])
def test_delivery_plan_with_the_fader_down(
    fake: FakeCubase, master: Path, monkeypatch: pytest.MonkeyPatch, plain_db: float | None
) -> None:
    svc = delivery_service(fake)
    monkeypatch.setattr(
        svc, "get_parameter", lambda *_a, **_k: SimpleNamespace(parameter=SimpleNamespace(plain=plain_db))
    )
    with pytest.raises(PreconditionFailedError) as refused:
        svc.delivery_plan(str(master), "apple")
    assert (refused.value.code, "-oo" in str(refused.value)) == ("BAD_REQUEST", True)
