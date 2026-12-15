"""Every MCP tool forwards its arguments to the service (TW-1701, review finding T-01).

A spy stands in for :class:`CubaseService`: it records the method each tool calls and binds the
arguments to the real method's signature. For every tool and every argument:

- an argument with the same name in the service method arrives with the value the client sent;
- any other argument changes the recorded call when its value changes (nothing is dropped);
- a tool with ``dry_run`` called without it passes ``dry_run=True`` to the service.

The spy raises after recording, so every tool ends in a tool error; only the recorded call matters.
"""

from __future__ import annotations

import inspect
from collections.abc import AsyncIterator
from typing import Any, cast

import pytest
from mcp.client import Client

from trackwright.core.service import CubaseService
from trackwright.errors import TrackwrightError
from trackwright.server import build_server

pytestmark = pytest.mark.anyio


class Spy:
    """Records ``(method, bound arguments)`` for every service method a tool calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __getattr__(self, name: str) -> Any:
        real = getattr(CubaseService, name)

        def record(*args: Any, **kwargs: Any) -> None:
            bound = inspect.signature(real).bind(None, *args, **kwargs)
            bound.apply_defaults()
            arguments = dict(bound.arguments)
            arguments.pop("self", None)
            self.calls.append((name, arguments))
            raise TrackwrightError("spy", code="SPY")

        return record


@pytest.fixture
def spy() -> Spy:
    return Spy()


@pytest.fixture
async def client(spy: Spy) -> AsyncIterator[Client]:
    async with Client(build_server(cast("CubaseService", spy))) as connected:
        yield connected


def _resolve(schema: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    if "$ref" in schema:
        return _resolve(defs[schema["$ref"].split("/")[-1]], defs)
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [o for o in schema[key] if o.get("type") != "null"]
            return _resolve(options[0], defs)
    return schema


def value(schema: dict[str, Any], defs: dict[str, Any], variant: int, seed: int = 0) -> Any:
    """A valid value for ``schema``: ``variant`` 0 and 1 differ, and so do different ``seed`` values."""
    schema = _resolve(schema, defs)
    if "enum" in schema or "const" in schema:
        options = schema.get("enum", [schema.get("const")])
        return options[variant % len(options)]
    kind = schema.get("type")
    if kind == "boolean":
        return bool(variant)
    if kind in ("integer", "number"):
        low = schema.get("minimum", schema.get("exclusiveMinimum", 0) + 1)
        high = schema.get("maximum", low + 100)
        span = int(high - low) + 1
        number = low + (2 * seed + variant + 1) % span
        if span > 1 and variant == 1 and number == low + (2 * seed + 1) % span:
            number = low + (2 * seed + 2) % span
        return number
    if kind == "string":
        return f"v{variant}s{seed}"
    if kind == "array":
        return [value(schema.get("items", {"type": "string"}), defs, variant, seed)]
    if kind == "object" and schema.get("title") == "AutomationPoint":  # exactly one of plain/value
        return {"position": f"{variant + 1}. 1. 1. 0", "plain": -10.0 - variant - seed}
    if kind == "object":
        props = schema.get("properties", {})
        if not props:
            return {f"k{variant}s{seed}": variant}
        names = schema.get("required", props)
        return {name: value(props[name], defs, variant, seed * 10 + i) for i, name in enumerate(names)}
    return f"v{variant}s{seed}"


def same(sent: Any, received: Any) -> bool:
    if sent == received:
        return True
    if hasattr(received, "model_dump"):
        return bool(received.model_dump(mode="json", exclude_unset=True) == sent)
    if isinstance(received, (list, tuple)) and isinstance(sent, list) and len(sent) == len(received):
        return all(same(s, r) for s, r in zip(sent, received, strict=True))
    return False


async def tools(client: Client) -> list[Any]:
    return list((await client.list_tools()).tools)


async def recorded(client: Client, spy: Spy, name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    spy.calls.clear()
    result = await client.call_tool(name, args)
    assert spy.calls, (name, args, [getattr(b, "text", b) for b in result.content])
    return spy.calls[-1]


def base_args(tool: Any, variant: int, *, every: bool) -> dict[str, Any]:
    schema = tool.input_schema
    defs = schema.get("$defs", {})
    props = schema.get("properties", {})
    names = props if every else schema.get("required", [])
    seeds = {name: i for i, name in enumerate(props)}
    return {name: value(props[name], defs, variant, seeds[name]) for name in names}


async def test_every_argument_reaches_the_service(client: Client, spy: Spy) -> None:
    checked = 0
    for tool in await tools(client):
        props = tool.input_schema.get("properties", {})
        defs = tool.input_schema.get("$defs", {})
        base = base_args(tool, 0, every=True)
        method, call = await recorded(client, spy, tool.name, base)
        for seed, (name, sent) in enumerate(base.items()):
            if name in call:
                assert same(sent, call[name]), (tool.name, method, name, sent, call[name])
            changed = dict(base, **{name: value(props[name], defs, 1, seed)})
            if changed[name] == sent:
                continue  # a single-valued enum: nothing to vary
            _, other = await recorded(client, spy, tool.name, changed)
            assert repr(other) != repr(call), (tool.name, name, "argument dropped on the way to the service")
            checked += 1
    assert checked > 100


# Navigation tools that apply at once by default (decided in TW-1401, documented in the tools chapter).
APPLY_BY_DEFAULT = {"cubase_set_position"}


async def test_dry_run_defaults_to_true_at_the_service(client: Client, spy: Spy) -> None:
    with_dry_run = [t for t in await tools(client) if "dry_run" in t.input_schema.get("properties", {})]
    assert len(with_dry_run) >= 20
    for tool in with_dry_run:
        args = base_args(tool, 0, every=False)
        args.pop("dry_run", None)
        method, call = await recorded(client, spy, tool.name, args)
        expected = tool.name not in APPLY_BY_DEFAULT
        assert tool.input_schema["properties"]["dry_run"].get("default") is expected, tool.name
        assert call.get("dry_run") is expected, (tool.name, method, call)
        _, applied = await recorded(client, spy, tool.name, dict(args, dry_run=False))
        assert applied.get("dry_run") is False, (tool.name, applied)
