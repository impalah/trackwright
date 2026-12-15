"""Outputs of the read tools (E05)."""

from __future__ import annotations

from pydantic import Field

from trackwright.core.models.common import ParameterInfo, TrackInfo, _Out


class StatusOut(_Out):
    connected: bool
    simulated: bool = Field(description="true when answering from the built-in simulator, not Cubase")
    session: str | None
    script_version: str | None
    packaged_script_version: str | None = Field(default=None, description="the script this Trackwright installs")
    script_outdated: bool | None = Field(
        default=None,
        description="Cubase runs another script than the packaged one: "
        "install it (trackwright setup) and restart Cubase",
    )
    host_app: str | None
    host_version: str | None
    insert_slots: int | None
    mixer_access: bool
    transport_access: bool
    commands_bound: int | None
    writes_enabled: bool
    allowed_tracks: list[str]
    analysis_enabled: bool = Field(default=False, description="[analysis] enabled: audio files may be read")
    workspace_enabled: bool = Field(
        default=False, description="[workspace] enabled: the Trackwright/ folder may be written in the project folder"
    )


class TrackListOut(_Out):
    total: int
    tracks: list[TrackInfo]
    note: str = "tracks without a mixer channel (marker, folder) are not listed"


class Section(_Out):
    kind: str = Field(description="Inserts, Strips, Sends, Panner...")
    title: str
    ref: str


class SelectedChannelOut(_Out):
    track: TrackInfo | None = Field(description="null when the selected track has no mixer channel or none is selected")
    sections: list[Section]


class PluginInSlot(_Out):
    name: str
    plugin_uid: str
    ref: str


class SlotInfo(_Out):
    index: int
    empty: bool
    ref: str
    plugin: PluginInSlot | None


class InsertsOut(_Out):
    track: TrackInfo
    slots: list[SlotInfo]


class PluginEntry(_Out):
    name: str
    vendor: str
    version: str
    uid: str
    sub_categories: str


class PluginCatalogOut(_Out):
    collection: str | None
    total: int
    matched: int
    offset: int
    items: list[PluginEntry]


class ParametersOut(_Out):
    target: str
    target_ref: str
    target_name: str
    total: int
    offset: int
    scanned: int
    items: list[ParameterInfo]
    next_offset: int = Field(description="offset to pass to get the following parameters")
    truncated: bool = Field(description="true when more parameters remain after next_offset")


class ParameterOut(_Out):
    target: str
    target_ref: str
    target_name: str
    parameter: ParameterInfo


class TimePosition(_Out):
    time: str
    format: str | None


class TransportOut(_Out):
    cursor: TimePosition
    cycle_left: TimePosition | None
    cycle_right: TimePosition | None
    tempo_bpm: float | None


class ChangeEvent(_Out):
    kind: str
    tag: int | None
    ref: str | None
    title: str | None
    still_valid: bool | None = Field(description="null when the object was not checked (see unchecked)")


class ChangesOut(_Out):
    events: list[ChangeEvent]
    dropped: int
    more: bool = Field(default=False, description="more events are waiting: call again (script 1.6.3+)")
    unchecked: int = Field(description="events whose object was not looked up (only the first 20 objects are)")
    advice: str
