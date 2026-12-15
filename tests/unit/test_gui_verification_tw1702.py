"""TW-1702: a selection, cursor or locator that has not landed stops the tool before any edit.

Real Cubase applies these changes a moment after the request and reports them through callbacks; the
simulator models that with :meth:`FakeCubase.lag`. Before TW-1702 a lagging selection made a single-track
delete act on the track selected before (reported as verified) and a lagging cursor made a range delete
remove the wrong span on every track (review findings I-01, I-02; probes p05 and p06).

Simulator-modelled: how long Cubase takes is not modelled, only that the change arrives late or never.
"""

from __future__ import annotations

import math

import pytest

from trackwright.core.policy import WritePolicy
from trackwright.core.service import CubaseService
from trackwright.errors import TrackwrightError, VerificationFailedError
from trackwright.fake import FakeCubase, FakeExports, FakeLauncher
from trackwright.jsontypes import JsonObject


def service(fake: FakeCubase, *, settle: float = 0.0, **policy: object) -> CubaseService:
    return CubaseService(
        fake,
        WritePolicy(enabled=True, **policy),  # type: ignore[arg-type]
        sleep=lambda _s: None,
        settle_timeout=settle,
        launcher=FakeLauncher(fake),
        exports=FakeExports(),  # type: ignore[arg-type]
    )


def events(fake: FakeCubase) -> dict[str, list[tuple[float, float]]]:
    return {t: list(fake.track_events[fake.channel_by_title(t).id]) for t in ("POC-INSTR", "POC-TEST")}


def test_single_track_delete_refuses_when_the_selection_does_not_land(fake: FakeCubase) -> None:
    svc = service(fake, allowed_tracks=("POC-INSTR",))
    assert fake.objects[fake.selected].title == "POC-TEST"
    before = events(fake)
    fake.lag("selection")
    with pytest.raises(VerificationFailedError) as caught:
        svc.edit_range("1", "3", "delete", track="POC-INSTR", dry_run=False)
    assert caught.value.code == "SELECTION_NOT_APPLIED"
    assert events(fake) == before  # neither the requested track nor the one selected before was touched


def test_a_selection_that_lands_late_but_in_time_is_waited_for(fake: FakeCubase) -> None:
    svc = service(fake, settle=1.0)
    fake.lag("selection", calls=3)
    out = svc.edit_range("1", "3", "delete", track="POC-INSTR", dry_run=False)
    assert out.applied is True
    assert out.verified is True
    assert events(fake)["POC-TEST"] == FakeCubase().track_events[fake.channel_by_title("POC-TEST").id]


def test_selection_changed_during_the_delete_stops_before_deleting(fake: FakeCubase) -> None:
    svc = service(fake)
    other = fake.channel_by_title("POC-TEST").id
    before = events(fake)
    original = fake._op_cmd_run
    splits = {"n": 0}

    def run(p: JsonObject) -> JsonObject:
        result = original(p)
        if p.get("key") == "edit.split_at_cursor":
            splits["n"] += 1
            if splits["n"] == 2:
                fake._select(other)  # something else selects another track between the split and the delete
        return result

    fake.override("cmd.run", run)
    with pytest.raises(VerificationFailedError) as caught:
        svc.edit_range("1", "3", "delete", track="POC-INSTR", dry_run=False)
    assert caught.value.code == "SELECTION_NOT_APPLIED"
    assert events(fake)["POC-TEST"] == before["POC-TEST"]


def test_range_edit_refuses_when_the_cursor_does_not_move(fake: FakeCubase) -> None:
    svc = service(fake)
    before = events(fake)
    fake.lag("cursor", times=10)
    with pytest.raises(VerificationFailedError) as caught:
        svc.edit_range("10", "20", "delete_time", dry_run=False)
    assert caught.value.code == "CURSOR_NOT_MOVED"
    assert events(fake) == before


def test_range_edit_refuses_when_a_locator_is_not_set(fake: FakeCubase) -> None:
    svc = service(fake)
    before = events(fake)
    fake.lag("locators")
    with pytest.raises(VerificationFailedError) as caught:
        svc.edit_range("10", "20", "delete_time", dry_run=False)
    assert caught.value.code == "LOCATOR_NOT_SET"
    assert events(fake) == before


def test_range_edit_refuses_when_the_locators_move_before_the_edit(fake: FakeCubase) -> None:
    svc = service(fake)
    before = events(fake)
    original = fake._op_cmd_run

    def run(p: JsonObject) -> JsonObject:
        if p.get("key") == "tool.range":
            fake.transport["cycleLeft"] = "1. 1. 1.  0"  # someone moves the left locator meanwhile
        return original(p)

    fake.override("cmd.run", run)
    with pytest.raises(VerificationFailedError) as caught:
        svc.edit_range("10", "20", "delete_time", dry_run=False)
    assert caught.value.code == "LOCATOR_NOT_SET"
    assert events(fake) == before


def test_range_in_bars_refuses_when_the_cursor_does_not_move(fake: FakeCubase) -> None:
    svc = service(fake)
    fake.lag("cursor")
    with pytest.raises(VerificationFailedError) as caught:
        svc.edit_range("3. 1. 1. 0", "5. 1. 1. 0", "delete", unit="bars")
    assert caught.value.code == "CURSOR_NOT_MOVED"


def test_split_at_locators_refuses_when_a_locator_is_not_set(fake: FakeCubase) -> None:
    svc = service(fake)
    before = events(fake)
    fake.lag("locators")
    with pytest.raises(VerificationFailedError) as caught:
        svc.split_at_locators("2", "4", unit="seconds", dry_run=False)
    assert caught.value.code == "LOCATOR_NOT_SET"
    assert "edit.split_loop" not in fake.fired
    assert events(fake) == before


def test_export_refuses_before_the_dialog_when_a_locator_is_not_set(fake: FakeCubase) -> None:
    svc = service(fake)
    fake.lag("locators")
    with pytest.raises(VerificationFailedError) as caught:
        svc.export_mix("start", start="2", end="30", dry_run=False)
    assert caught.value.code == "LOCATOR_NOT_SET"
    assert "file.export_audio_mixdown" not in fake.fired


def test_set_position_reports_a_lagging_cursor_instead_of_raising(fake: FakeCubase) -> None:
    svc = service(fake)
    fake.lag("cursor")
    out = svc.set_position("cursor", "5", unit="seconds")
    assert out.verified is False


def test_set_position_refuses_a_locator_that_does_not_land(fake: FakeCubase) -> None:
    svc = service(fake)
    fake.lag("locators")
    with pytest.raises(VerificationFailedError) as caught:
        svc.set_position("cycle_left", "5", unit="seconds", dry_run=False)
    assert caught.value.code == "LOCATOR_NOT_SET"


def test_lag_model_of_the_simulator(fake: FakeCubase) -> None:
    instr = fake.channel_by_title("POC-INSTR").id
    fake.lag("selection", calls=2)
    fake.call("da.param.set", {"id": instr, "tag": 4000, "value": 1, "scope": "mixer"})
    assert fake.call("da.base")["base"] != instr  # 1st request after it: not yet
    assert fake.call("da.base")["base"] == instr  # 2nd: landed
    fake.lag("cursor", calls=math.inf)
    fake.call("transport.setTime", {"which": "locator", "display": "secondary", "time": "0:00:07.000"})
    for _ in range(5):
        fake.call("transport.get")
    assert fake.transport["locator"] == "1. 1. 1.  0"  # never landed
    fake.call("transport.setTime", {"which": "locator", "display": "secondary", "time": "0:00:07.000"})
    assert fake.transport["locator"] != "1. 1. 1.  0"  # the lag only applied to the next change


def test_errors_are_trackwright_errors() -> None:
    assert issubclass(VerificationFailedError, TrackwrightError)
