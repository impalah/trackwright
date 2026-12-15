"""Read tools (E05): state of the project, tracks, plugins and parameters, never changed."""

from __future__ import annotations

from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from trackwright.core.models import (
    ChangesOut,
    InsertsOut,
    ParameterOut,
    ParametersOut,
    PluginCatalogOut,
    ProjectOut,
    SelectedChannelOut,
    StatusOut,
    TrackListOut,
    TransportOut,
)
from trackwright.core.service import CubaseService
from trackwright.tools.common import (
    READ,
    TargetArg,
    TrackArg,
    run,
)


def register(server: MCPServer, service: CubaseService) -> None:
    @server.tool(annotations=READ, description="Connection, script version, capabilities and write policy.")
    async def cubase_status() -> StatusOut:
        return await run(service.status)

    @server.tool(annotations=READ, description="All mixer channels with name, uid, volume, mute, solo and routing.")
    async def cubase_list_tracks(
        offset: Annotated[int, Field(ge=0)] = 0, limit: Annotated[int, Field(ge=1, le=128)] = 32
    ) -> TrackListOut:
        return await run(lambda: service.list_tracks(offset, limit))

    @server.tool(annotations=READ, description="The selected track and its sections (Inserts, Strips, Sends...).")
    async def cubase_get_selected_channel() -> SelectedChannelOut:
        return await run(service.get_selected_channel)

    @server.tool(
        annotations=READ,
        description="The insert slots of a track and the plugin loaded in each "
        "(8 in Cubase Elements; cubase_status gives insert_slots).",
    )
    async def cubase_list_inserts(track: TrackArg = "selected") -> InsertsOut:
        return await run(lambda: service.list_inserts(track))

    @server.tool(annotations=READ, description="Plugins that can be loaded in an insert slot (name, vendor, uid).")
    async def cubase_list_available_plugins(
        track: TrackArg = "selected",
        slot: Annotated[int, Field(ge=1, le=16)] = 1,
        filter: Annotated[str | None, Field(description="text to match in name, vendor or category")] = None,  # noqa: A002
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=40)] = 20,
    ) -> PluginCatalogOut:
        return await run(lambda: service.list_available_plugins(track, slot, filter, offset, limit))

    @server.tool(annotations=READ, description="Parameters of the channel, of a plugin or of the strip EQ.")
    async def cubase_list_parameters(
        target: TargetArg,
        track: TrackArg = "selected",
        offset: Annotated[int, Field(ge=0, description="use next_offset from the previous page")] = 0,
        limit: Annotated[int, Field(ge=1, le=25)] = 25,
        filter: Annotated[str | None, Field(description="text to match in the parameter title")] = None,  # noqa: A002
    ) -> ParametersOut:
        return await run(lambda: service.list_parameters(track, target, offset, limit, filter))

    @server.tool(annotations=READ, description="One parameter, by tag, with its display value and units.")
    async def cubase_get_parameter(target: TargetArg, tag: int, track: TrackArg = "selected") -> ParameterOut:
        return await run(lambda: service.get_parameter(track, target, tag))

    @server.tool(
        annotations=READ,
        description="Properties of the open project: tempo, time signature at the cursor, cycle, punch, pre/post-roll, "
        "metronome, precount, transport state, record modes and the project folder. Says which properties the "
        "Cubase API does not expose (sample rate, length, name).",
    )
    async def cubase_get_project(
        include_folders: Annotated[
            bool, Field(description="find the project folder from the files Cubase has open (lsof)")
        ] = True,
    ) -> ProjectOut:
        return await run(lambda: service.get_project(include_folders=include_folders))

    @server.tool(annotations=READ, description="Cursor position, cycle locators and tempo.")
    async def cubase_get_transport() -> TransportOut:
        return await run(service.get_transport)

    @server.tool(
        annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=False),
        description="Changes Cubase reported since this server's last call (hints to re-read objects); with "
        "more=true, call again.",
    )
    async def cubase_poll_changes() -> ChangesOut:
        return await run(service.poll_changes)
