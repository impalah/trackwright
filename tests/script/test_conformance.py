"""TW-1408: the simulator answers with the same shapes as the real script (quality review F-01, F-04, S-11).

Unit tests run against ``FakeCubase``; these tests make sure it does not drift from the script that runs
inside Cubase. Both receive the same operations; the answers are compared by structure (keys and value
types), error codes and clamping, not by values (the two in-memory projects differ).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from tests.script.node_harness import NODE, Harness
from tests.script.test_automation_controls import EXPECTED_KEYS
from trackwright.core.tags import CHANNEL_TAGS
from trackwright.cubase import SCRIPT_PATH
from trackwright.errors import TrackwrightError
from trackwright.fake import FakeCubase
from trackwright.ops import ALL_OPS

pytestmark = [pytest.mark.node, pytest.mark.skipif(NODE is None, reason="node is not installed")]
JsonObject = dict[str, Any]
FAKE_ONLY = {"simulated"}  # how Trackwright tells the simulator apart: intentionally absent from the script


@pytest.fixture(scope="module")
def pair() -> Iterator[tuple[Harness, FakeCubase, JsonObject]]:
    harness = Harness()
    harness.sid = harness.call("hello")["r"]["sessionId"]
    fake = FakeCubase()
    fake.call("hello")
    ids = harness.step(state=True)["state"]["ids"]
    audio = fake.channel_by_title("POC-TEST").id

    def first_insert_slot(children: Callable[[int], JsonObject], channel: int) -> int:
        inserts = next(i["id"] for i in children(channel)["items"] if i["type"] == "Inserts")
        return int(children(inserts)["items"][0]["id"])

    slots = {
        "script": first_insert_slot(
            lambda i: harness.call("da.children", {"id": i, "scope": "mixer"})["r"], ids["audio"]
        ),
        "fake": first_insert_slot(lambda i: fake.call("da.children", {"id": i, "scope": "mixer"}), audio),
    }
    yield harness, fake, {"script": ids["audio"], "fake": audio, "slots": slots}
    harness.close()


def shape(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items() if k not in FAKE_ONLY}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    if isinstance(value, bool) or value is None:
        return type(value).__name__
    return "number" if isinstance(value, int | float) else type(value).__name__


def differences(script: Any, fake: Any, path: str = "") -> list[str]:
    if isinstance(script, dict) and isinstance(fake, dict):
        found = [f"{path}.{k}: only in the script" for k in script.keys() - fake.keys()]
        found += [f"{path}.{k}: only in the simulator" for k in fake.keys() - script.keys()]
        for key in script.keys() & fake.keys():
            found += differences(script[key], fake[key], f"{path}.{key}")
        return found
    if isinstance(script, list) and isinstance(fake, list):
        return differences(script[0], fake[0], f"{path}[]") if script and fake else []
    if script == fake or {script, fake} <= {"NoneType", "str"} or {script, fake} <= {"NoneType", "number"}:
        return []  # an error text may be null or empty; a value Cubase has not reported yet is null
    return [f"{path}: script {script} vs simulator {fake}"]


def both(pair: tuple[Harness, FakeCubase, JsonObject], op: str, params: JsonObject) -> tuple[JsonObject, JsonObject]:
    harness, fake, ids = pair

    def bind(side: str) -> JsonObject:
        named = {"AUDIO": ids[side], "SLOT": ids["slots"][side]}
        return {k: named[v] if isinstance(v, str) and v in named else v for k, v in params.items()}

    script_params, fake_params = bind("script"), bind("fake")
    answer = harness.call(op, script_params)
    script = answer["r"] if answer["ok"] else {"error": answer["err"]["code"]}
    try:
        simulated = fake.call(op, fake_params)
    except TrackwrightError as exc:
        simulated = {"error": exc.code}
    return script, simulated


OPERATIONS: list[tuple[str, JsonObject]] = [
    ("hello", {}),
    ("status", {}),
    ("capabilities", {}),
    ("transport.get", {}),
    ("cmd.list", {}),
    ("auto.list", {}),
    ("da.base", {"scope": "mixer"}),
    ("da.channels", {"scope": "mixer", "limit": 4}),
    ("da.channels", {"scope": "mixer", "limit": 4, "tags": [1024, 9999]}),
    ("da.children", {"id": "AUDIO", "scope": "mixer"}),
    ("da.children", {"id": "AUDIO", "scope": "mixer", "limit": 0}),
    ("da.object", {"id": "AUDIO", "scope": "mixer"}),
    ("da.params", {"id": "AUDIO", "scope": "mixer", "limit": 3}),
    ("da.param.get", {"id": "AUDIO", "tag": 1027, "scope": "mixer"}),
    ("da.param.set", {"id": "AUDIO", "tag": 1027, "value": 1, "scope": "mixer"}),
    ("da.param.set", {"id": "AUDIO", "tag": 1027, "value": 0, "scope": "mixer"}),
    ("cmd.canPerform", {"key": "edit.undo"}),
    # TW-1719 (F-01): the writes and the reads the first set left out, in an order that keeps both projects
    # comparable (the plug-in goes into an empty slot only after the slot has been listed).
    ("ping", {"echo": "x"}),
    ("events", {}),
    ("events", {"since": -1}),  # TW-1722: by sequence, nothing removed
    ("events", {"since": 0}),
    ("events", {"since": 10**6}),  # beyond the counter: the script was reloaded
    ("da.convert", {"id": "AUDIO", "tag": 1025, "process": 0.5, "scope": "mixer"}),
    ("da.convert", {"id": "AUDIO", "tag": 1025, "plain": 0, "scope": "mixer"}),
    ("da.param.setDisplay", {"id": "AUDIO", "tag": 1024, "value": "POC-TEST", "scope": "mixer"}),
    ("pm.collections", {"slot": "SLOT", "scope": "mixer"}),
    ("pm.entries", {"slot": "SLOT", "collection": 0, "limit": 2, "scope": "mixer"}),
    ("pm.entries", {"slot": "SLOT", "collection": 0, "filter": "eq", "scope": "mixer"}),
    ("pm.set", {"slot": "SLOT", "uid": "946051208E29496E804F64A825C8A047", "scope": "mixer"}),
    ("sel.step", {"direction": "next"}),
    ("sel.step", {"direction": "prev"}),
    ("transport.setTime", {"which": "locator", "display": "primary", "time": "2. 1. 1.  0"}),
    ("transport.setTempo", {"bpm": 120}),
    ("auto.control", {"key": "volume"}),
    ("auto.control", {"key": "pan", "touch": False}),
    ("cmd.run", {"key": "transport.start"}),
    ("cmd.run", {"key": "transport.stop"}),
]


@pytest.mark.parametrize(("op", "params"), OPERATIONS, ids=[f"{o}{sorted(p)}" for o, p in OPERATIONS])
def test_same_shape(pair: tuple[Harness, FakeCubase, JsonObject], op: str, params: JsonObject) -> None:
    script, simulated = both(pair, op, params)
    assert differences(shape(script), shape(simulated)) == []


@pytest.mark.parametrize(
    ("op", "params"),
    [
        ("da.param.set", {"id": "AUDIO", "tag": 1027, "value": 2, "scope": "mixer"}),
        ("da.param.get", {"id": 999999, "tag": 1027, "scope": "mixer"}),
        ("da.channels", {"scope": "mixer", "tags": list(range(1000, 1017))}),
        ("nope.op", {}),
        # TW-1719 (F-01)
        ("da.param.setDisplay", {"id": "AUDIO", "tag": 1024, "value": 3, "scope": "mixer"}),
        ("da.param.setDisplay", {"id": 999999, "tag": 1024, "value": 3, "scope": "mixer"}),
        ("da.param.setDisplay", {"id": "AUDIO", "tag": 1024, "value": "x", "expectTitle": "nope", "scope": "mixer"}),
        # pm.entries with a collection out of range is left to Cubase's getPluginCollectionByIndex, which the Node
        # harness does not model (it ignores the index) and which has not been observed: not compared here.
        ("pm.set", {"slot": "SLOT", "uid": "", "scope": "mixer"}),
        ("pm.set", {"slot": "SLOT", "uid": "5B38F28281144FFE80285FF7CCF20483", "scope": "mixer"}),  # now taken
        ("sel.step", {"direction": "up"}),
        ("transport.setTime", {"which": "x", "time": "1. 1. 1.  0"}),
        ("transport.setTime", {"which": "locator", "display": "x", "time": "1. 1. 1.  0"}),
        ("transport.setTime", {"which": "locator", "display": "primary", "time": ""}),
        ("transport.setTempo", {"bpm": 5}),
        ("auto.control", {"key": "nope"}),
        ("auto.control", {"key": "pan", "value": 3}),
        ("cmd.run", {"key": "nope"}),
    ],
)
def test_same_errors(pair: tuple[Harness, FakeCubase, JsonObject], op: str, params: JsonObject) -> None:
    script, simulated = both(pair, op, params)
    assert "error" in script
    assert simulated.get("error") == script["error"]


def test_limits_are_clamped_alike(pair: tuple[Harness, FakeCubase, JsonObject]) -> None:
    """Verified in Cubase (2026-11-14): limit 0 returns one item."""
    script, simulated = both(pair, "da.children", {"id": "AUDIO", "scope": "mixer", "limit": 0})
    assert len(script["items"]) == len(simulated["items"]) == 1


def test_a_missing_tag_reads_alike(pair: tuple[Harness, FakeCubase, JsonObject]) -> None:
    script, simulated = both(pair, "da.channels", {"scope": "mixer", "limit": 2, "tags": [9999]})
    assert script["items"][0]["values"]["9999"]["process"] == simulated["items"][0]["values"]["9999"]["process"] == -1


# ---------------------------------------------------------------- lists copied between the three sides
def script_text() -> str:
    return SCRIPT_PATH.read_text(encoding="utf-8")


def test_automation_keys_match() -> None:
    assert list(FakeCubase.AUTO_KEYS) == list(EXPECTED_KEYS)


def test_default_channel_tags_match() -> None:
    match = re.search(r"var tags = \(p\.tags && p\.tags\.length\) \? p\.tags : \[([\d, ]+)\]", script_text())
    assert match is not None
    script_tags = [int(t) for t in match.group(1).split(",")]
    assert script_tags == list(CHANNEL_TAGS)
    assert FakeCubase().call("da.channels", {"scope": "mixer", "limit": 1})["items"][0]["values"].keys() == {
        str(t) for t in CHANNEL_TAGS
    }


def test_every_operation_has_a_simulator_handler() -> None:
    fake = FakeCubase()
    missing = [op for op in sorted(ALL_OPS) if not hasattr(fake, "_op_" + op.replace(".", "_"))]
    assert missing == []


def test_the_write_guard_reports_the_scope_base(pair: tuple[Harness, FakeCubase, JsonObject]) -> None:
    """TW-1719 (F-03): a write in the mixer scope reports the mixer as its base, in both."""
    harness, fake, _ = pair
    mixer = harness.step(state=True)["state"]["ids"]["mixer"]
    script, simulated = both(pair, "da.param.set", {"id": "AUDIO", "tag": 1027, "value": 0, "scope": "mixer"})
    assert script["guard"]["base"] == mixer
    assert simulated["guard"]["base"] == fake.mixer.id
