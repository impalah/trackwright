"""Write and navigation tools (E06) and automation (TW-1207)."""

from __future__ import annotations

from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from trackwright.core.models import (
    AutomationPoint,
    AutomationRecordOut,
    AutomationTargetsOut,
    ConvertOut,
    InsertPluginOut,
    PositionOut,
    SelectOut,
    TempoOut,
    TrackEdgesOut,
    WriteOut,
)
from trackwright.core.service import CubaseService
from trackwright.tools.common import (
    NAVIGATE,
    WRITE,
    DryRunArg,
    TargetArg,
    TimeArg,
    TrackArg,
    run,
)


def register(server: MCPServer, service: CubaseService) -> None:
    @server.tool(
        annotations=WRITE,
        description="Set a parameter (process 0..1 or plain units) and verify it. On the channel, routing "
        "(input/output), name and selection are refused: READ_ONLY_PARAM.",
    )
    async def cubase_set_parameter(
        track: TrackArg,
        target: TargetArg,
        tag: int,
        value: float,
        unit: Literal["process", "plain"] = "process",
        expect_title: Annotated[str | None, Field(description="refuse if the parameter title differs")] = None,
        dry_run: DryRunArg = True,
    ) -> WriteOut:
        return await run(
            lambda: service.set_parameter(
                track, target, tag, value, unit=unit, dry_run=dry_run, expect_title=expect_title
            )
        )

    @server.tool(annotations=WRITE, description="Load a plugin (by uid) into an empty insert slot and verify it.")
    async def cubase_insert_plugin(
        track: TrackArg,
        slot: Annotated[int, Field(ge=1, le=16)],
        plugin_uid: Annotated[str, Field(description="uid from cubase_list_available_plugins")],
        dry_run: DryRunArg = True,
    ) -> InsertPluginOut:
        return await run(lambda: service.insert_plugin(track, slot, plugin_uid, dry_run=dry_run))

    @server.tool(annotations=WRITE, description="Volume (normalized 0..1), mute, solo or record arm of any track.")
    async def cubase_set_track_mix(
        track: TrackArg,
        volume: Annotated[float | None, Field(ge=0, le=1, description="normalized fader value")] = None,
        mute: bool | None = None,
        solo: bool | None = None,
        record_arm: bool | None = None,
        dry_run: DryRunArg = True,
    ) -> WriteOut:
        return await run(
            lambda: service.set_track_mix(
                track, volume=volume, mute=mute, solo=solo, record_arm=record_arm, dry_run=dry_run
            )
        )

    @server.tool(annotations=WRITE, description="Rename a track (refuses names used by another track).")
    async def cubase_rename_track(
        track: TrackArg, new_name: Annotated[str, Field(min_length=1, max_length=64)], dry_run: DryRunArg = True
    ) -> WriteOut:
        return await run(lambda: service.rename_track(track, new_name, dry_run=dry_run))

    @server.tool(
        annotations=NAVIGATE,
        description="Where one track's events start and end (TW-1610): walks its event edges with Locate Next "
        "Event from start (seconds) up to end, then puts the cursor and the selection back. First and last "
        "edge give the track's extent. An event starting exactly at 0 s is not seen; silence inside an event "
        "is not seen either (analyze an export for that). Transport stopped.",
    )
    async def cubase_track_edges(
        track: TrackArg,
        start: Annotated[str, Field(description="project time to start from (seconds)")] = "0",
        end: Annotated[str | None, Field(description="stop after this time; null = to the last edge")] = None,
        limit: Annotated[int, Field(ge=1, le=400, description="most edges to walk (each takes a moment)")] = 100,
    ) -> TrackEdgesOut:
        return await run(lambda: service.track_edges(track, start=start, end=end, limit=limit))

    @server.tool(annotations=NAVIGATE, description="Select a track, or the next/previous one. Single selection.")
    async def cubase_select_track(
        track: Annotated[str | None, Field(description="track selector; omit when using step")] = None,
        step: Literal["next", "previous"] | None = None,
    ) -> SelectOut:
        return await run(lambda: service.select_track(track, step))

    @server.tool(
        annotations=NAVIGATE,
        description="Move the cursor or a cycle locator (transport stopped). The locators are saved with "
        "the project, so moving them needs writes enabled; the cursor does not.",
    )
    async def cubase_set_position(
        which: Literal["cursor", "cycle_left", "cycle_right"],
        time: TimeArg,
        unit: Literal["bars", "seconds"] = "bars",
        dry_run: Annotated[bool, Field(description="true: only show the current and requested positions")] = False,
    ) -> PositionOut:
        return await run(lambda: service.set_position(which, time, unit=unit, dry_run=dry_run))

    @server.tool(annotations=WRITE, description="Set the project tempo in BPM (20..300).")
    async def cubase_set_tempo(bpm: Annotated[float, Field(ge=20, le=300)], dry_run: DryRunArg = True) -> TempoOut:
        return await run(lambda: service.set_tempo(bpm, dry_run=dry_run))

    @server.tool(
        annotations=NAVIGATE,
        description="Parameters of a track that can be automated (volume, pan, sends, channel EQ, pre-filter, "
        "quick controls, insert plugin parameters), with the Cubase parameter bound to each. Selects the track.",
    )
    async def cubase_list_automation_targets(track: TrackArg) -> AutomationTargetsOut:
        return await run(lambda: service.list_automation_targets(track))

    @server.tool(
        annotations=NAVIGATE,
        description="Exact conversion done by Cubase between a parameter's real units (dB, Hz...) and its "
        "normalized 0..1 value, in either direction. Give plain or value. Changes nothing (selects the track).",
    )
    async def cubase_convert_value(
        track: TrackArg,
        parameter: Annotated[str, Field(description="key from cubase_list_automation_targets, e.g. 'volume'")],
        plain: Annotated[float | None, Field(description="value in real units, e.g. -20 (dB)")] = None,
        value: Annotated[float | None, Field(description="normalized value 0..1")] = None,
    ) -> ConvertOut:
        return await run(lambda: service.convert_value(track, parameter, plain=plain, value=value))

    @server.tool(
        annotations=WRITE,
        description="Record an automation curve on a track parameter: plays the project from just before the "
        "first point and moves the parameter through the points (linear in between). Audible. Optionally "
        "verifies with a read-back pass. Positions are bars in the project's time signature. "
        "Give each point as plain (real units, preferred) "
        "or value.",
    )
    async def cubase_record_automation(
        track: TrackArg,
        parameter: Annotated[str, Field(description="key from cubase_list_automation_targets, e.g. 'volume'")],
        points: Annotated[list[AutomationPoint], Field(min_length=1, max_length=64)],
        verify: Annotated[bool, Field(description="play again with read automation to check the curve")] = True,
        dry_run: DryRunArg = True,
    ) -> AutomationRecordOut:
        return await run(lambda: service.record_automation(track, parameter, points, dry_run=dry_run, verify=verify))
