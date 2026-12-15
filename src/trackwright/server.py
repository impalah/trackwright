"""The Trackwright MCP server: tool registration on top of :class:`~trackwright.core.service.CubaseService`.

Every tool is a thin async wrapper: it runs the blocking service call in a worker thread and turns
:class:`~trackwright.errors.TrackwrightError` into an MCP tool error ``"CODE: message"`` so the
model can read it and correct itself.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from trackwright import SERVER_NAME, __version__
from trackwright.core.service import CubaseService
from trackwright.tools import podcast_checks, podcast_plans, project, reading, writing
from trackwright.tools.common import run, tool_error

__all__ = ["INSTRUCTIONS", "build_server", "run", "tool_error"]

INSTRUCTIONS = """\
Trackwright controls a running Cubase through its MIDI Remote API.

Rules for using these tools:
- Designate tracks with the `track` selector: "selected", "uid:<UID>" (stable, preferred) or an exact name.
  Take uids from cubase_list_tracks. Object `ref`s are only valid until Cubase reloads the script.
  When applying a dry run, pass the `track_uid` it returned: "selected" may point elsewhere by then.
- Every tool that modifies the project has `dry_run` (default true). First call it with dry_run=true,
  show the plan to the user, and only after the user agrees call it again with dry_run=false.
- Writes are never retried automatically. After a TIMEOUT the outcome is unknown: read the value back.
- Commands report a `command_class`. "dialog" means Cubase opened a dialog that the user must complete:
  never claim it is done. "ui_selection" commands act on the Cubase window selection, which these tools
  cannot see: ask the user to check the result.
- Routing (inputs, outputs, send destinations) cannot be changed through this API.
- With [writes] allowed_tracks set, only those tracks can be changed: tools that can affect every track
  (range edits on all tracks, split at locators, cubase_run_command) fail with NOT_ALLOWED.
- Podcast-style editing: cubase_edit_range works in seconds and acts on every track in the range.
- Never save on your own initiative: cubase_save_project only when the user asks to save, after a dry run.
- Automation: list the parameters with cubase_list_automation_targets, then record a curve with
  cubase_record_automation. Recording plays the project (audible) and writes the track's automation.
  Give points in real units ("plain": -20 for -20 dB, 1000 for 1 kHz, pan -100 left..0..+100 right):
  Cubase converts them exactly. Never guess
  normalized values; use cubase_convert_value when you need one.
- If a tool fails with WRITES_DISABLED, writes are disabled in the user's Trackwright configuration.
"""

GROUPS = (reading, writing, project, podcast_checks, podcast_plans)


def build_server(service: CubaseService) -> MCPServer:
    server: MCPServer = MCPServer(name=SERVER_NAME, version=__version__, instructions=INSTRUCTIONS)
    for group in GROUPS:
        group.register(server, service)
    return server
