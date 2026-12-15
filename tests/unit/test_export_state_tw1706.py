"""TW-1706: export and import state that survives a script reload, says when it is lost, and stays bounded."""

from __future__ import annotations

import pytest

from tests.support import make_host
from tests.unit.test_export_solo_tw1605 import service, solos
from trackwright.core import exporting
from trackwright.fake import FakeCubase, FakeExports


def test_the_solo_is_restored_on_the_same_track_after_a_script_reload(fake: FakeCubase) -> None:
    """I-06: runtime ids are reassigned on reload; the restore used to write the solo of another object."""
    svc = service(fake)
    out = svc.export_mix("start", solo=["POC-TEST"], start="2", end="30", dry_run=False)
    fake.reload_script()  # Cubase reloads the MIDI Remote scripts while the dialog is open
    fake.pending_dialog = None
    start = len(fake.calls)
    done = svc.export_mix("cancel", since=out.since)
    written = [p["id"] for op, p in fake.calls[start:] if op == "da.param.set"]
    assert written == [fake.channel_by_title("POC-TEST").id]
    assert done.solo_restored is True
    assert solos(svc)["POC-TEST"] is False


def test_a_track_removed_meanwhile_is_reported(fake: FakeCubase) -> None:
    svc = service(fake)
    out = svc.export_mix("start", solo=["POC-TEST"], start="2", end="30", dry_run=False)
    fake.pending_dialog = None
    fake.channel_by_title("POC-TEST").uid = "gone"  # another track now, as far as the uid goes
    done = svc.export_mix("cancel", since=out.since)
    assert done.solo_restored is False
    assert any("could not restore the solo of POC-TEST: TRACK_NOT_FOUND" in n for n in done.notes)


def test_an_unknown_start_is_said_not_guessed(fake: FakeCubase) -> None:
    """I-06: a server restarted between start and confirm cannot know which solos the start changed."""
    exports = FakeExports()
    svc = service(fake, exports)
    exports.add("/Projects/P/Mixdown/mix.wav", 28.0, modified=2e9)
    done = svc.export_mix("confirm", since=1e9, expected_seconds=28.0, folder="/Projects/P/Mixdown")
    assert done.status == "done"
    assert done.verified is True  # the duration still checks the file
    assert any("does not know the start phase" in n for n in done.notes)


def test_a_start_without_solo_changes_is_known(fake: FakeCubase) -> None:
    exports = FakeExports()
    svc = service(fake, exports)
    out = svc.export_mix("start", start="2", end="30", dry_run=False)
    fake.pending_dialog = None
    exports.add("/Projects/P/Mixdown/mix.wav", 28.0, modified=(out.since or 0) + 1)
    done = svc.export_mix("confirm", since=out.since, expected_seconds=28.0, folder="/Projects/P/Mixdown")
    assert done.verified is True
    assert not any("does not know" in n for n in done.notes)


def test_remembered_exports_are_bounded(fake: FakeCubase, monkeypatch: pytest.MonkeyPatch) -> None:
    """I-11: starts never confirmed used to stay in memory for the life of the server."""
    svc = service(fake)
    monkeypatch.setattr(exporting, "MAX_EXPORTS", 3)
    monkeypatch.setattr("trackwright.core.exporting.time.time", lambda: 5.0)
    for since in (1.0, 2.0, 3.0, 4.0):
        svc._remember_export(since, [])
    assert list(svc._export_solo) == [2.0, 3.0, 4.0]
    monkeypatch.setattr("trackwright.core.exporting.time.time", lambda: 4.0 + exporting.EXPORT_MEMORY_SECONDS + 1)
    svc._remember_export(1e12, [])
    assert list(svc._export_solo) == [1e12]


def test_session_changes_are_bounded() -> None:
    client, _, _ = make_host()
    for i in range(500):
        client.session_changes.append({"old": str(i), "new": str(i + 1), "at": 0.0})
    assert len(client.session_changes) < 500
    assert len(client.stats()["session_changes"]) == 10
