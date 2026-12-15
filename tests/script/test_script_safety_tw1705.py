"""TW-1705: script 1.6.2: expiring queued requests, safe automation touches, and the reassembler of I-07.

Run against the real script under Node.js with the emulated Cubase API; the clock is the harness's.
Whether a request really waits in the queue while the macOS file picker blocks Cubase is not observed
here (review finding S-01 is suspected); these tests prove what the script does when it does.
"""

from __future__ import annotations

import pytest

from tests.script.node_harness import NODE, Harness
from trackwright import protocol

pytestmark = pytest.mark.node

if NODE is None:  # pragma: no cover - depends on the machine
    pytest.skip("node is not installed: the MIDI Remote script tests need Node.js", allow_module_level=True)


def tempo(h: Harness) -> float:
    return float(h.call("transport.get")["r"]["tempoBPM"])


def test_a_request_older_than_its_ttl_is_not_run(h: Harness) -> None:
    before = tempo(h)
    queued = h.step(frames=h.frames_for("transport.setTempo", {"bpm": 90}, ttl_ms=200))
    assert Harness.decode(queued["sent"]) == []  # queued for the idle tick
    h.step(advance=500)  # the caller has given up meanwhile
    replies = Harness.decode(h.step(idle=1)["sent"])
    assert [r["err"]["code"] for r in replies] == ["EXPIRED"]
    assert tempo(h) == before
    assert h.call("status")["r"]["expired"] == 1


def test_a_request_within_its_ttl_runs(h: Harness) -> None:
    h.step(frames=h.frames_for("transport.setTempo", {"bpm": 90}, ttl_ms=2000))
    h.step(advance=100)
    replies = Harness.decode(h.step(idle=1)["sent"])
    assert replies[0]["ok"] is True
    assert tempo(h) == 90


def test_requests_without_ttl_never_expire(h: Harness) -> None:
    h.step(frames=h.frames_for("transport.setTempo", {"bpm": 95}))
    h.step(advance=60_000)
    assert Harness.decode(h.step(idle=1)["sent"])[0]["ok"] is True


def test_a_refused_value_leaves_the_control_untouched(h: Harness) -> None:
    refused = h.call("auto.control", {"key": "pan", "touch": True, "value": 2})
    assert refused["err"]["code"] == "BAD_REQUEST"
    after = h.call("auto.control", {"key": "pan", "value": 0.5})["r"]
    assert after["touchedBefore"] is False
    assert after["touched"] is False


def test_stop_and_deactivation_release_every_touch(h: Harness) -> None:
    h.call("auto.control", {"key": "volume", "touch": True, "value": 0.5})
    h.call("auto.control", {"key": "pan", "touch": True, "value": 0.5})
    assert h.call("cmd.run", {"key": "transport.stop"})["ok"] is True
    controls = {c["key"]: c for c in h.call("auto.list")["r"]["controls"]}
    assert not controls["volume"]["touched"]
    assert not controls["pan"]["touched"]
    h.call("auto.control", {"key": "volume", "touch": True})
    h.step(deactivate=True)
    h.step(state=True)  # the page is gone: the touch was released on the way out (no reply to read)


def test_a_stray_frame_does_not_destroy_a_legitimate_assembly(h: Harness) -> None:
    payload = protocol.encode_payload(protocol.make_request("ping", "r-big", h.sid, {"echo": "x" * 400}))
    frames = protocol.build_frames(payload, 77)
    assert len(frames) >= 2
    stray = protocol.build_frames(protocol.encode_payload({"x": "y" * 400}), 77)[:1]
    stray[0][7] = len(frames) + 1  # same sequence number, another fragment count
    sent = h.step(frames=[frames[0], *stray, *frames[1:]])["sent"]
    replies = Harness.decode(sent)
    assert [r["r"]["echo"] for r in replies] == ["x" * 400]


def test_a_full_assembly_table_drops_the_oldest(h: Harness) -> None:
    for seq in range(1, 40):  # first fragments only: assemblies that never complete
        payload = protocol.encode_payload(protocol.make_request("ping", f"p{seq}", h.sid, {"echo": "z" * 400}))
        h.step(frames=protocol.build_frames(payload, seq)[:1])
    payload = protocol.encode_payload(protocol.make_request("ping", "fresh", h.sid, {"echo": "new" * 100}))
    replies = Harness.decode(h.step(frames=protocol.build_frames(payload, 100))["sent"])
    assert [r["rid"] for r in replies] == ["fresh"]
