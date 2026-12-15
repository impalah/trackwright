"""What every tool module shares (TW-1723): argument types, annotations, and running a service call."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated

import anyio.to_thread
from loguru import logger
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from trackwright.errors import TrackwrightError

TrackArg = Annotated[str, Field(description='"selected", "uid:<UID>" (from cubase_list_tracks) or an exact track name')]
TargetArg = Annotated[
    str,
    Field(description="'channel' (track parameters), 'insert:N' (plugin in slot N, 1..insert_slots) or 'strip:eq'"),
]
DryRunArg = Annotated[bool, Field(description="true (default): only return the plan; false: apply it")]
TimeArg = Annotated[str, Field(description="'3. 1. 1. 0' (bar. beat. 16th. tick) or, with unit=seconds, '0:00:02.000'")]

READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
NAVIGATE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
REPORT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
"""TW-1711 (D-12): writes only new files in the workspace (a report), never changes the project: no dry run."""
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=False)


def tool_error(exc: TrackwrightError) -> ToolError:
    text = f"{exc.code}: {exc.message}"
    if exc.details:
        text += f" | details: {json.dumps(exc.details, ensure_ascii=False, default=str)}"
    return ToolError(text)


async def run[T](fn: Callable[[], T]) -> T:
    """Run a blocking service call off the event loop and map domain errors to tool errors."""
    try:
        return await anyio.to_thread.run_sync(fn)
    except TrackwrightError as exc:
        logger.info("tool error {}", exc)
        raise tool_error(exc) from exc
    except Exception as exc:  # C-15: a bug must still reach the client with a stable code, not a bare traceback
        logger.exception("unexpected error in a tool")
        error = TrackwrightError(f"unexpected error: {type(exc).__name__}: {exc}", code="INTERNAL_ERROR")
        raise tool_error(error) from exc
