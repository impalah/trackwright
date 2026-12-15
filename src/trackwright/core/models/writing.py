"""Outputs of the write, navigation, command and automation tools (E06, E07, TW-1207) and of the launcher."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from trackwright.commands import CommandClass
from trackwright.core.models.common import Change, _Out
from trackwright.core.models.reading import TimePosition


class WriteOut(_Out):
    dry_run: bool
    target: str
    track_uid: str | None = Field(
        default=None, description='"uid:<UID>" of the track: pass it as `track` when applying a dry run'
    )
    changes: list[Change]
    verified: bool | None = Field(description="all changes read back as requested (null in dry runs)")
    note: str | None = None


class InsertPluginOut(_Out):
    dry_run: bool
    track: str
    track_uid: str | None = Field(
        default=None, description='"uid:<UID>" of the track: pass it as `track` when applying a dry run'
    )
    slot: int
    plugin_uid: str
    plugin_name: str
    inserted: bool | None
    verified: bool | None
    plugin_ref: str | None


class SelectOut(_Out):
    selected_before: str | None
    selected_after: str | None
    verified: bool


class PositionOut(_Out):
    dry_run: bool
    which: str
    requested: str
    before: TimePosition | None
    after: TimePosition | None
    verified: bool | None
    note: str | None = None


class TempoOut(_Out):
    dry_run: bool
    before: float | None
    requested: float
    after: float | None
    verified: bool | None


CommandStatus = Literal["planned", "fired", "awaiting_user", "pending_confirmation", "done", "not_found"]


class CommandOut(_Out):
    dry_run: bool
    key: str
    category: str
    name: str
    command_class: CommandClass
    can_perform: bool | None
    status: CommandStatus
    verified: bool | Literal["not_observable"] | None
    instructions: str | None = None
    details: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class AutomationPoint(BaseModel):
    """One point of an automation curve (input): give ``plain`` (real units) or ``value`` (normalized)."""

    model_config = ConfigDict(extra="forbid")
    position: str = Field(
        description="bar position, e.g. '9. 1. 1. 0' (bar. beat. 16th. tick), in the time signature at the cursor"
    )
    plain: float | None = Field(
        default=None, description="value in real units (dB, Hz...), converted exactly by Cubase. Preferred."
    )
    value: float | None = Field(default=None, ge=0, le=1, description="normalized value 0..1 (use plain instead)")

    @model_validator(mode="after")
    def _one_value(self) -> AutomationPoint:
        if (self.plain is None) == (self.value is None):
            raise ValueError("give exactly one of plain or value")
        return self


class AutomationTarget(_Out):
    parameter: str = Field(description="key to pass to cubase_record_automation, e.g. 'volume' or 'insert1.p1'")
    title: str | None = Field(description="the Cubase parameter bound to it, e.g. 'Compressor / Threshold'")
    value: float | None
    display: str | None = Field(description="current value as Cubase shows it, in real units (dB, Hz, L/R...)")
    available: bool = Field(description="false when nothing is bound (empty insert slot, unassigned quick control)")
    converts_units: bool = Field(description="plain values (real units) are accepted for this parameter")


class AutomationTargetsOut(_Out):
    track: str
    targets: list[AutomationTarget]
    note: str = "the track was selected: automation controls follow the selected track"


class ResolvedPoint(_Out):
    position: str
    value: float = Field(description="normalized value written")
    plain: float | None = Field(description="the value in real units, when given or converted")


class ConvertOut(_Out):
    track: str
    parameter: str
    title: str | None
    plain: float
    value: float = Field(description="normalized value 0..1")
    note: str = "exact conversion by Cubase (convertParameterPlainToProcessValue / ProcessValueToPlain)"


class WrittenPoint(_Out):
    position: str
    value: float
    display: str | None


class AutomationRecordOut(_Out):
    dry_run: bool
    track: str
    parameter: str
    title: str | None
    value_before: float | None
    display_before: str | None
    start: str = Field(description="where playback starts (pre-roll before the first point)")
    points: list[ResolvedPoint] = Field(description="the curve, with the normalized value used for each point")
    written: list[WrittenPoint]
    complete: bool | None = Field(
        default=None, description="playback reached the last point (false: stopped early, the curve is cut)"
    )
    read_automation: bool | None = Field(
        default=None, description="the track's read automation (R) after recording: on, the curve plays (TW-1616)"
    )
    verified: bool | None = Field(description="a read-back pass followed the curve (null when not verified)")
    mismatches: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class LaunchOut(_Out):
    status: Literal["planned", "already_running", "running_without_script", "ready", "awaiting_user"]
    app: str
    dry_run: bool
    process_running: bool
    script_version: str | None
    project: str | None
    instructions: str | None = None
