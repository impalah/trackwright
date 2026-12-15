"""TW-1704: cleanup that neither stops at the first failure nor hides the operation's error (I-04, I-05, I-08).

Before TW-1704, a timeout while releasing the automation touch left Cubase playing with Write automation on
(probe p04), and an error in a ``finally`` replaced a destructive command's "TIMEOUT, outcome unknown".
Simulator-modelled: the timeouts are injected; whether Cubase executed the timed-out call is assumed.
"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

import pytest

from trackwright.bridge import BridgeClient
from trackwright.core.base import restoring
from trackwright.core.models import AutomationPoint
from trackwright.core.policy import WritePolicy
from trackwright.core.service import CubaseService
from trackwright.errors import BridgeUnavailableError, HostError, RequestTimeoutError, TrackwrightError
from trackwright.fake import FakeCubase
from trackwright.jsontypes import JsonObject

POINTS = [AutomationPoint(position="2. 1. 1. 0", value=0.2), AutomationPoint(position="3. 1. 1. 0", value=0.8)]


def service(fake: FakeCubase) -> CubaseService:
    return CubaseService(fake, WritePolicy(enabled=True), sleep=lambda _s: None, settle_timeout=0.0)


def flags(fake: FakeCubase) -> tuple[float, float]:
    channel = fake.channel_by_title("POC-TEST")
    return channel.params[4013].value, channel.params[4014].value  # Write, Read


def timing_out_auto_control(fake: FakeCubase, *, when: str) -> None:
    original = fake._op_auto_control
    count = {"n": 0}

    def flaky(p: JsonObject) -> JsonObject:
        count["n"] += 1
        result = original(p)  # Cubase executed it; only the answer is lost
        if (when == "first" and count["n"] == 1) or (when == "release" and p.get("touch") is False):
            raise RequestTimeoutError("auto.control timed out", outcome_unknown=True)
        return result

    fake.override("auto.control", flaky)


def test_a_timed_out_first_touch_is_still_released(fake: FakeCubase) -> None:
    timing_out_auto_control(fake, when="first")
    with pytest.raises(TrackwrightError) as caught:
        service(fake).record_automation("POC-TEST", "volume", POINTS, dry_run=False, verify=False)
    assert caught.value.code == "TIMEOUT"
    assert fake.auto_touched == set()
    assert fake.playing is False
    assert flags(fake)[0] == 0  # Write back off


def test_a_failing_release_does_not_stop_the_rest_of_the_cleanup(fake: FakeCubase) -> None:
    timing_out_auto_control(fake, when="release")
    with pytest.raises(TrackwrightError) as caught:
        service(fake).record_automation("POC-TEST", "volume", POINTS, dry_run=False, verify=False)
    assert caught.value.code == "CLEANUP_FAILED"
    assert any("release the control: TIMEOUT" in e for e in caught.value.details["cleanup_errors"])
    assert fake.playing is False
    assert flags(fake) == (0, 1)  # Write off, Read on (TW-1616)


def test_the_transport_stops_even_after_a_script_reload(fake: FakeCubase) -> None:
    original = fake._op_auto_control
    count = {"n": 0}

    def reloading(p: JsonObject) -> JsonObject:
        result = original(p)
        count["n"] += 1
        if count["n"] == 2:
            fake.reload_script()  # Cubase reloads the script in the middle of the recording
        return result

    fake.override("auto.control", reloading)
    with pytest.raises(TrackwrightError) as caught:
        service(fake).record_automation("POC-TEST", "volume", POINTS, dry_run=False, verify=False)
    assert caught.value.code == "STALE_SESSION"
    assert fake.playing is False  # stopped although the session changed
    assert caught.value.details["cleanup_errors"]  # the flags could not be restored by id: reported


def test_a_cleanup_error_does_not_hide_a_destructive_timeout(fake: FakeCubase) -> None:
    original = fake._op_cmd_run

    def run(p: JsonObject) -> JsonObject:
        if p.get("key") == "edit.delete_time":
            original(p)
            raise RequestTimeoutError("no answer for cmd.run", outcome_unknown=True)
        if p.get("key") == "tool.select":
            raise HostError("Cubase is busy", code="CANNOT_PERFORM")
        return original(p)

    fake.override("cmd.run", run)
    with pytest.raises(TrackwrightError) as caught:
        service(fake).edit_range("10", "20", "delete_time", dry_run=False)
    assert caught.value.code == "TIMEOUT"
    assert caught.value.details["outcome"] == "unknown"
    assert any("Object Selection" in e and "CANNOT_PERFORM" in e for e in caught.value.details["cleanup_errors"])


def test_restoring_runs_every_step_and_keeps_the_original_error() -> None:
    ran: list[str] = []

    def failing() -> None:
        ran.append("a")
        raise HostError("busy", code="BUSY")

    def body() -> None:
        with restoring() as cleanup:
            cleanup.add("a", failing)
            cleanup.add("b", lambda: ran.append("b"))
            raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        body()
    assert ran == ["a", "b"]

    with pytest.raises(TrackwrightError) as caught, restoring() as cleanup:
        cleanup.add("a", failing)
    assert caught.value.code == "CLEANUP_FAILED"
    assert caught.value.details["cleanup_errors"] == ["a: BUSY: busy"]

    with restoring() as cleanup:
        cleanup.add("b", lambda: ran.append("c"))
    assert ran[-1] == "c"


class _ClosingSocket:
    """A socket that connects and accepts the request, then closes without answering."""

    def __enter__(self) -> _ClosingSocket:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def settimeout(self, _t: float) -> None:
        return None

    def connect(self, _path: str) -> None:
        return None

    def sendall(self, _data: bytes) -> None:
        return None

    def recv(self, _n: int) -> bytes:
        return b""


class _BrokenSocket(_ClosingSocket):
    def sendall(self, _data: bytes) -> None:
        raise BrokenPipeError("broken pipe")


@pytest.mark.parametrize(
    ("make", "op", "outcome"),
    [
        (_ClosingSocket, "cmd.run", "unknown"),
        (_ClosingSocket, "transport.get", None),
        (_BrokenSocket, "da.param.set", "unknown"),
        (_BrokenSocket, "da.channels", None),
    ],
)
def test_a_write_the_bridge_may_have_received_has_an_unknown_outcome(
    tmp_path: Path, make: type[_ClosingSocket], op: str, outcome: str | None
) -> None:
    client = BridgeClient(tmp_path / "bridge.sock", connect=lambda: _as_socket(make()))
    with pytest.raises(BridgeUnavailableError) as caught:
        client.request(op, {})
    assert caught.value.details.get("outcome") == outcome
    assert caught.value.details["op"] == op
    assert caught.value.details["sent"] is not False  # never retried as "not sent"


def _as_socket(fake: Any) -> socket.socket:
    return fake  # type: ignore[no-any-return]
