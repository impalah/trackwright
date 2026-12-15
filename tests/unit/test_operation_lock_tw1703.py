"""TW-1703: one Cubase operation at a time, within a process and across processes (review finding I-03).

Before the lock, a selecting tool running in parallel with a single-track delete made the delete act on
the other track (probe p07: 3 of 3 runs, twice reported as verified).
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from trackwright.core.base import read_operation
from trackwright.core.locking import OperationLock
from trackwright.core.policy import WritePolicy
from trackwright.core.service import CubaseService
from trackwright.errors import TrackwrightError
from trackwright.fake import FakeCubase
from trackwright.jsontypes import JsonObject


def slow(fake: FakeCubase, delay: float = 0.002) -> None:
    """Each request takes a moment, as an idle tick in Cubase does, so threads interleave."""
    real = fake.call

    def call(op: str, params: JsonObject | None = None, *, session: str | None = None) -> JsonObject:
        time.sleep(delay)
        return real(op, params, session=session)

    fake.call = call  # type: ignore[method-assign]


def test_parallel_selection_never_redirects_a_single_track_delete(fake: FakeCubase) -> None:
    slow(fake)
    svc = CubaseService(fake, WritePolicy(enabled=True), sleep=time.sleep, settle_timeout=0.05)
    instr = fake.channel_by_title("POC-INSTR").id
    test = fake.channel_by_title("POC-TEST").id
    before = list(fake.track_events[instr])
    stop = threading.Event()
    errors: list[BaseException] = []

    def other_client() -> None:
        while not stop.is_set():
            try:
                svc.select_track("POC-INSTR")
            except TrackwrightError as exc:  # BUSY is fine: it sent nothing
                errors.append(exc)

    thread = threading.Thread(target=other_client)
    thread.start()
    try:
        time.sleep(0.01)
        out = svc.edit_range("1", "3", "delete", track="POC-TEST", dry_run=False)
    finally:
        stop.set()
        thread.join()
    assert out.applied is True
    assert fake.track_events[instr] == before
    assert fake.track_events[test] != FakeCubase().track_events[test]
    assert all(getattr(e, "code", "") == "BUSY" for e in errors)


def test_an_operation_that_waits_too_long_is_busy_and_sends_nothing(fake: FakeCubase) -> None:
    lock = OperationLock(wait=0.05)
    svc = CubaseService(fake, WritePolicy(enabled=True), sleep=lambda _s: None, operations=lock)
    entered, release = threading.Event(), threading.Event()

    def holder() -> None:
        with lock.hold("other"):
            entered.set()
            release.wait(5)

    thread = threading.Thread(target=holder)
    thread.start()
    entered.wait(5)
    sent = len(fake.calls)
    try:
        with pytest.raises(TrackwrightError) as caught:
            svc.set_tempo(100, dry_run=False)
    finally:
        release.set()
        thread.join()
    assert caught.value.code == "BUSY"
    assert caught.value.details["outcome"] == "not_executed"
    assert len(fake.calls) == sent


def test_reads_do_not_wait_for_a_running_operation(fake: FakeCubase) -> None:
    lock = OperationLock(wait=0.05)
    svc = CubaseService(fake, WritePolicy(enabled=True), sleep=lambda _s: None, operations=lock)
    with lock.hold("recording"):
        result: list[Any] = []
        thread = threading.Thread(target=lambda: result.append(svc.list_tracks()))
        thread.start()
        thread.join(5)
    assert result
    assert len(result[0].tracks) == 3


def test_a_read_cannot_write(fake: FakeCubase, monkeypatch: pytest.MonkeyPatch) -> None:
    svc = CubaseService(fake, WritePolicy(enabled=True), sleep=lambda _s: None)
    real = svc.get_transport.__wrapped__  # type: ignore[attr-defined]

    def writing(self: CubaseService) -> Any:
        self.call("transport.setTempo", {"bpm": 90})
        return real(self)

    monkeypatch.setattr(CubaseService, "get_transport", read_operation(writing))
    with pytest.raises(TrackwrightError) as caught:
        svc.get_transport()
    assert caught.value.code == "INTERNAL_ERROR"
    assert fake.tempo == 120


def test_nested_operations_do_not_deadlock(fake: FakeCubase) -> None:
    lock = OperationLock(wait=0.05)
    with lock.hold("outer"), lock.hold("inner"):
        assert lock.held
    assert not lock.held
    svc = CubaseService(fake, WritePolicy(enabled=True), sleep=lambda _s: None, operations=lock)
    with lock.hold("tool"):
        assert svc.set_tempo(100, dry_run=False).after == 100  # a tool called inside another operation


def test_two_servers_share_one_lock_file(tmp_path: Path) -> None:
    path = tmp_path / "sock" / "operations.lock"
    first, second = OperationLock(path, wait=0.05), OperationLock(path, wait=0.05)
    entered, release = threading.Event(), threading.Event()

    def holder() -> None:
        with first.hold("edit_range"):
            entered.set()
            release.wait(5)

    thread = threading.Thread(target=holder)
    thread.start()
    entered.wait(5)
    try:
        with pytest.raises(TrackwrightError) as caught, second.hold("select_track"):
            pass
    finally:
        release.set()
        thread.join()
    assert caught.value.code == "BUSY"
    assert "another Trackwright server" in caught.value.message
    with second.hold("select_track"):  # free again
        pass
    assert path.stat().st_mode & 0o777 == 0o600


def test_the_simulator_is_thread_safe(fake: FakeCubase) -> None:
    def hammer() -> None:
        for _ in range(200):
            fake.call("transport.get")
            fake.call("da.base")

    threads = [threading.Thread(target=hammer) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(fake.calls) == 1600
