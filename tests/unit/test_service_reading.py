"""Read tools (E05) against the simulator."""

from __future__ import annotations

import pytest

from trackwright.commands import COMMANDS
from trackwright.core.policy import WritePolicy
from trackwright.core.service import CubaseService
from trackwright.cubase import SCRIPT_VERSION
from trackwright.errors import HostError, NotFoundError, PreconditionFailedError, StaleSessionError, TrackwrightError
from trackwright.fake import FakeCubase
from trackwright.jsontypes import JsonObject

STUDIO_EQ = "946051208E29496E804F64A825C8A047"


def test_status(service: CubaseService) -> None:
    status = service.status()
    assert status.connected is True
    assert status.simulated is True
    assert status.script_version == SCRIPT_VERSION
    assert status.mixer_access is True
    assert status.commands_bound == len(COMMANDS)
    assert status.writes_enabled is True


def test_status_reports_policy(readonly: CubaseService) -> None:
    assert readonly.status().writes_enabled is False


def test_list_tracks_deduplicates_and_describes(service: CubaseService, fake: FakeCubase) -> None:
    tracks = service.list_tracks()
    assert tracks.total == 3
    names = [t.name for t in tracks.tracks]
    assert names == ["Stereo Out", "POC-INSTR", "POC-TEST"]
    audio = tracks.tracks[2]
    assert audio.selected is True
    assert audio.mute is False
    assert audio.output == "Stereo Out"
    assert audio.input == "Stereo In"
    assert audio.volume is not None
    assert audio.volume.display == "0.79"
    assert audio.track == f"uid:{fake.channel_by_title('POC-TEST').uid}"
    assert service.list_tracks(offset=1, limit=1).tracks[0].name == "POC-INSTR"


def test_list_tracks_paginates_many_channels() -> None:
    fake = FakeCubase(tracks=tuple(("AudioChannel", f"T{i:02d}") for i in range(40)))
    service = CubaseService(fake, WritePolicy())
    assert service.list_tracks(limit=100).total == 41


def test_track_resolution(service: CubaseService, fake: FakeCubase) -> None:
    uid = fake.channel_by_title("POC-INSTR").uid
    assert service.list_inserts(f"uid:{uid}").track.name == "POC-INSTR"
    assert service.list_inserts("POC-INSTR").track.uid == uid
    assert service.list_inserts("name:POC-INSTR").track.uid == uid
    with pytest.raises(NotFoundError) as exc:
        service.list_inserts("Vocals")
    assert exc.value.code == "TRACK_NOT_FOUND"
    assert "POC-TEST" in exc.value.details["available"]


def test_ambiguous_track_name() -> None:
    service = CubaseService(FakeCubase(tracks=(("AudioChannel", "Gtr"), ("AudioChannel", "Gtr"))), WritePolicy())
    with pytest.raises(PreconditionFailedError) as exc:
        service.list_inserts("Gtr")
    assert exc.value.code == "TRACK_AMBIGUOUS"
    assert len(exc.value.details["candidates"]) == 2


def test_selected_track_without_mixer_channel(service: CubaseService, fake: FakeCubase) -> None:
    fake.selected = -1
    assert service.get_selected_channel().track is None
    with pytest.raises(NotFoundError) as exc:
        service.list_inserts("selected")
    assert exc.value.code == "NO_SELECTION"


def test_get_selected_channel_sections(service: CubaseService) -> None:
    out = service.get_selected_channel()
    assert out.track is not None
    assert out.track.name == "POC-TEST"
    assert [s.kind for s in out.sections] == ["InputFilter", "Panner", "Inserts", "Strips", "Sends"]
    assert all(s.ref.startswith("tw1.") for s in out.sections)


def test_list_inserts_shows_loaded_plugin(service: CubaseService, fake: FakeCubase) -> None:
    slots = service.list_inserts("selected").slots
    assert len(slots) == 8
    assert all(s.empty for s in slots)
    service.insert_plugin("selected", 2, STUDIO_EQ, dry_run=False)
    slot = service.list_inserts("selected").slots[1]
    assert slot.empty is False
    assert slot.plugin is not None
    assert slot.plugin.name == "StudioEQ"
    assert slot.plugin.plugin_uid == STUDIO_EQ


def test_list_available_plugins(service: CubaseService) -> None:
    catalog = service.list_available_plugins("selected", 1, "dynamics")
    assert catalog.collection == "Por defecto"
    assert [p.name for p in catalog.items] == ["Compressor"]
    assert catalog.total == 3  # StudioEQ, Compressor, Brickwall Limiter (TW-1613)
    assert catalog.matched == 1
    with pytest.raises(NotFoundError) as exc:
        service.list_available_plugins("selected", 9)
    assert exc.value.code == "SLOT_NOT_FOUND"


def test_list_available_plugins_without_collection(service: CubaseService, fake: FakeCubase) -> None:
    original = fake._op_pm_collections
    fake.override("pm.collections", lambda p: {**original(p), "total": 0, "activeIndex": -1})
    with pytest.raises(NotFoundError) as exc:
        service.list_available_plugins("selected", 1)
    assert exc.value.code == "NO_COLLECTION"


def test_list_parameters_channel_and_filter(service: CubaseService) -> None:
    out = service.list_parameters("selected", "channel")
    assert out.total == 10
    assert {p.tag for p in out.items} >= {1024, 1025, 1027}
    filtered = service.list_parameters("selected", "channel", filter_text="vol")
    assert [p.title for p in filtered.items] == ["Volumen"]
    assert filtered.truncated is False


def test_list_parameters_targets(service: CubaseService) -> None:
    eq = service.list_parameters("selected", "strip:eq")
    assert eq.target_name == "EQ"
    assert eq.items[0].tag == 4232
    assert [p.title for p in eq.items[:4]] == ["EQ 1 Gain", "EQ 1 Freq", "EQ 1 Q", "EQ 2 Gain"]
    assert eq.total == 12
    with pytest.raises(PreconditionFailedError) as empty:
        service.list_parameters("selected", "insert:1")
    assert empty.value.code == "EMPTY_SLOT"
    service.insert_plugin("selected", 1, STUDIO_EQ, dry_run=False)
    assert service.list_parameters("selected", "insert:1").target_name == "StudioEQ"
    with pytest.raises(NotFoundError) as bad:
        service.list_parameters("selected", "sends:1")
    assert bad.value.code == "BAD_TARGET"


def test_strip_without_eq(service: CubaseService, fake: FakeCubase) -> None:
    for obj in fake.objects.values():
        if obj.type == "EQ":
            obj.type = "Gate"
    with pytest.raises(NotFoundError) as exc:
        service.list_parameters("selected", "strip:eq")
    assert exc.value.code == "EQ_NOT_FOUND"


def test_missing_section(service: CubaseService, fake: FakeCubase) -> None:
    audio = fake.channel_by_title("POC-TEST")
    audio.children = [c for c in audio.children if fake.objects[c].type != "Inserts"]
    with pytest.raises(NotFoundError, match="no Inserts"):
        service.list_inserts("selected")


def test_get_parameter(service: CubaseService) -> None:
    out = service.get_parameter("selected", "channel", 1025)
    assert out.parameter.title == "Volumen"
    assert out.parameter.automatable is True
    with pytest.raises(NotFoundError) as exc:
        service.get_parameter("selected", "channel", 9999)
    assert exc.value.code == "PARAM_NOT_FOUND"


def test_get_transport(service: CubaseService, fake: FakeCubase) -> None:
    out = service.get_transport()
    assert out.cursor.time == "1. 1. 1.  0"
    assert out.cursor.format == "Compases+Tiempos"
    assert out.tempo_bpm == 120
    original = fake._op_transport_get
    fake.override("transport.get", lambda p: {**original(p), "primary": {}})
    with pytest.raises(TrackwrightError) as exc:
        service.get_transport()
    assert exc.value.code == "UNAVAILABLE"


def test_poll_changes(service: CubaseService, fake: FakeCubase) -> None:
    instr = fake.channel_by_title("POC-INSTR").id
    service.set_track_mix("POC-TEST", mute=True, dry_run=False)
    fake.remove(instr)
    out = service.poll_changes()
    kinds = [(e.kind, e.still_valid) for e in out.events]
    assert ("param", True) in kinds
    assert ("mix.removed", False) in kinds
    assert out.dropped == 0
    assert "hint" in out.advice
    assert service.poll_changes().events == []


def test_poll_changes_with_drops(service: CubaseService, fake: FakeCubase) -> None:
    original = fake._op_events
    fake.override("events", lambda p: {**original(p), "dropped": 3})
    assert "dropped" in service.poll_changes().advice


def test_refs_belong_to_the_session(service: CubaseService, fake: FakeCubase) -> None:
    import base64
    import json

    body = service.list_tracks().tracks[2].ref.removeprefix("tw1.")
    ref = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert (ref["s"], ref["t"]) == (fake.session, "AudioChannel")


def test_script_reload_during_a_tool_stops_before_writing(service: CubaseService, fake: FakeCubase) -> None:
    """TW-1001: ids gathered before a reload must never reach a write."""
    original = fake._op_da_param_get

    def reload_then_read(p: dict[str, object]) -> dict[str, object]:
        fake.reload_script()  # Cubase reloads the script between the tool's reads
        return original(p)

    fake.override("da.param.get", reload_then_read)
    with pytest.raises(StaleSessionError, match="before any further write"):
        service.set_track_mix("POC-INSTR", mute=True, dry_run=False)
    assert not any(op == "da.param.set" for op, _ in fake.calls)


def test_session_pin_blocks_writes_after_a_silent_change(service: CubaseService, fake: FakeCubase) -> None:
    with service.pinned_session():
        service.call("hello")
        fake.session = "other"
        with pytest.raises(StaleSessionError) as caught:
            service.call("da.param.set", {"id": 1, "tag": 1025, "value": 0.5})
        assert caught.value.code == "STALE_SESSION"
    assert service.call("hello")["sessionId"] == "other"  # outside a tool there is no pin


def test_session_is_negotiated_lazily() -> None:
    class Lazy(FakeCubase):
        started = False

        @property
        def session_id(self) -> str | None:
            return self.session if self.started else None

        def _op_hello(self, p: dict[str, object]) -> dict[str, object]:
            self.started = True
            return super()._op_hello(p)

    lazy = Lazy()
    service = CubaseService(lazy, WritePolicy())
    assert service.session() == lazy.session
    assert lazy.calls[0][0] == "hello"


def test_missing_session_is_an_error() -> None:
    class NoSession(FakeCubase):
        @property
        def session_id(self) -> str | None:
            return None

    with pytest.raises(TrackwrightError) as exc:
        CubaseService(NoSession(), WritePolicy()).session()
    assert exc.value.code == "NO_SESSION"


def test_events_without_an_object_are_not_reported_as_gone(service: CubaseService, fake: FakeCubase) -> None:
    """TW-1403 (C-16)."""
    fake._event("project", -1)
    out = service.poll_changes()
    assert [(e.kind, e.ref, e.still_valid) for e in out.events] == [("project", None, None)]
    assert not any(op == "da.object" for op, _ in fake.calls)


def test_status_reports_an_outdated_script(fake: FakeCubase) -> None:
    """TW-1407 (S-04): against a real (non-simulated) host, a different running script is flagged."""
    from trackwright.core.policy import WritePolicy
    from trackwright.cubase import SCRIPT_VERSION

    class RealLooking:
        simulated = False

        def __init__(self) -> None:
            self.session_id = fake.session

        def call(self, op: str, params: dict[str, object] | None = None, **kw: object) -> dict[str, object]:
            result = fake.call(op, params)
            return {**result, "scriptVersion": "1.0.0"} if op == "hello" else result

    out = CubaseService(RealLooking(), WritePolicy()).status()
    assert (out.script_version, out.packaged_script_version, out.script_outdated) == ("1.0.0", SCRIPT_VERSION, True)


def test_status_in_the_simulator_is_never_outdated(service: CubaseService) -> None:
    assert service.status().script_outdated is None


# ---------------------------------------------------------------- events by sequence (TW-1722, I-09)
def _mute_toggles(fake: FakeCubase, n: int) -> None:
    audio = fake.channel_by_title("POC-TEST").id
    for _ in range(n):
        fake._event("param", audio, 4013)


def test_two_servers_both_see_every_event(fake: FakeCubase) -> None:
    """Reading no longer empties the script's buffer: another server's poll takes nothing from this one."""
    one = CubaseService(fake, WritePolicy(), sleep=lambda _s: None, settle_timeout=0.0)
    other = CubaseService(fake, WritePolicy(), sleep=lambda _s: None, settle_timeout=0.0)
    _mute_toggles(fake, 2)
    assert len(other.poll_changes().events) == 2
    assert len(one.poll_changes().events) == 2
    assert one.poll_changes().events == []  # each server keeps its own place
    _mute_toggles(fake, 1)
    assert len(one.poll_changes().events) == 1
    assert len(other.poll_changes().events) == 1


def test_an_answer_lost_on_the_way_loses_no_events(service: CubaseService, fake: FakeCubase) -> None:
    original = fake._op_events

    def lost(p: JsonObject) -> JsonObject:
        original(p)  # the script answered; the answer never arrived
        raise HostError("no answer", code="TIMEOUT")

    _mute_toggles(fake, 3)
    fake.override("events", lost)
    with pytest.raises(HostError):
        service.poll_changes()
    fake.override("events", original)
    assert len(service.poll_changes().events) == 3


def test_a_long_backlog_comes_in_pages(service: CubaseService, fake: FakeCubase) -> None:
    _mute_toggles(fake, 300)
    pages = [service.poll_changes() for _ in range(3)]
    assert [len(p.events) for p in pages] == [120, 120, 60]
    assert [p.more for p in pages] == [True, True, False]
    assert "call again" in pages[0].advice
    assert "call again" not in pages[2].advice
    assert service.poll_changes().events == []


def test_past_the_last_500_the_gap_is_counted(service: CubaseService, fake: FakeCubase) -> None:
    service.poll_changes()  # this server's place: the start
    _mute_toggles(fake, 650)
    first = service.poll_changes()
    assert first.dropped == 150
    assert "re-list" in first.advice


def test_a_reloaded_script_starts_the_count_again(service: CubaseService, fake: FakeCubase) -> None:
    _mute_toggles(fake, 2)
    assert len(service.poll_changes().events) == 2
    fake.reload_script()
    service.list_tracks()  # the new session is known
    _mute_toggles(fake, 5)
    assert len(service.poll_changes().events) == 5  # not the 3 after the old place


def test_an_older_script_hands_everything_over(service: CubaseService, fake: FakeCubase) -> None:
    """Script 1.6.2 and older ignore "since" and empty the buffer: the tool behaves as before."""
    original = fake._op_events
    fake.override("events", lambda p: original({}))
    _mute_toggles(fake, 2)
    out = service.poll_changes()
    assert (len(out.events), out.more) == (2, False)
    assert service.poll_changes().events == []
