"""Pieces every tool output shares (TW-1723: the models, split per group)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Value(_Out):
    process: float | None = Field(description="normalized value as stored by Cubase")
    display: str | None = Field(description="value as Cubase shows it (localized)")


class TrackInfo(_Out):
    track: str = Field(description='selector to reuse in other tools: "uid:<UID>" (stable across restarts)')
    uid: str
    name: str
    type: str = Field(description="AudioChannel, Synth, GroupChannel, OutputChannel...")
    ref: str = Field(description="opaque reference, valid only in the current script session")
    mixer_index: int | None
    selected: bool
    volume: Value | None
    mute: bool | None
    solo: bool | None
    input: str | None
    output: str | None


class ParameterInfo(_Out):
    tag: int = Field(description="stable identifier of the parameter for a given plugin/channel")
    title: str = Field(description="localized title")
    process: float | None
    display: str | None
    units: str | None
    plain: float | None = Field(description="value in real units (dB, Hz...) when the plugin provides it")
    value_type: str | None
    automatable: bool | None
    edit_locked: bool | None


class Change(_Out):
    tag: int
    title: str
    before: Value
    requested: float | str
    after: Value | None
    verified: bool | None


class ProjectSpan(_Out):
    """A span of project time, as text and in seconds (speech regions, silences, duck spans)."""

    start: str = Field(description="project time, h:mm:ss.mmm")
    end: str
    start_seconds: float
    end_seconds: float
