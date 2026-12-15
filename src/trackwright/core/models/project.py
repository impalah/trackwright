"""Project properties, range edits, export, save, import, settings and presets."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from trackwright.core.models.common import _Out


class Signature(_Out):
    text: str = Field(description="as Cubase shows it, e.g. '3/4'")
    numerator: int | None
    denominator: int | None


class Span(_Out):
    active: bool | None
    start: str | None
    end: str | None


class Roll(_Out):
    active: bool | None
    length: str | None


class Metronome(_Out):
    active: bool | None
    click_level: str | None
    in_record: bool | None
    in_playback: bool | None


class ProjectOut(_Out):
    tempo_bpm: float | None
    signature: Signature | None = Field(description="time signature at the cursor (verified with 4/4 and 3/4)")
    cycle: Span
    punch_in: bool | None
    punch_out: bool | None
    punch_range: Span
    pre_roll: Roll
    post_roll: Roll
    metronome: Metronome
    precount: bool | None
    transport: Literal["stopped", "playing", "recording", "unknown"]
    time_formats: list[str | None] = Field(description="primary and secondary time displays")
    modes: dict[str, str | None] = Field(description="record and playback modes, as Cubase shows them")
    project_folders: list[str] | None = Field(
        description="folders of the open project(s), deduced from the audio files Cubase has open; "
        "null when not requested, empty when Cubase has no audio file open"
    )
    unavailable: dict[str, str] = Field(description="properties the Cubase API does not expose, and why")


class RangeEditOut(_Out):
    dry_run: bool
    action: str
    start: str = Field(description="h:mm:ss.mmm")
    end: str
    length_seconds: float
    effect: str
    scope: str
    track: str | None = Field(default=None, description="the only track edited (single-track delete)")
    verify_track: str | None = Field(description="track whose event edges were probed to verify")
    applied: bool = False
    locators: list[str] = Field(default_factory=list, description="the range as bars, while editing")
    edges_before: list[str] = Field(default_factory=list, description="event edges (starts and ends) probed")
    edges_after: list[str] = Field(default_factory=list)
    undo_steps: int = Field(default=0, description="Undo steps that revert the edit in Cubase")
    verified: bool | None = None
    mismatches: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ExportedFileOut(_Out):
    path: str
    size_bytes: int
    duration_seconds: float | None
    difference_seconds: float | None = Field(default=None, description="duration minus the expected one")
    duration_matches: bool | None = Field(
        description="the duration equals the range: ±0.15 s, or ±(0.5 s + 0.2 %) for MP3/AAC/OGG (estimated)"
    )


class SoloChangeOut(_Out):
    track_uid: str
    name: str
    before: bool = Field(description="solo before the export")
    during: bool = Field(description="solo while exporting")
    restored: bool | None = Field(default=None, description="read back after confirm or cancel")


class ExportOut(_Out):
    phase: Literal["start", "confirm", "cancel"]
    status: Literal["planned", "awaiting_user", "done", "not_found", "cancelled"]
    dry_run: bool
    start: str | None = Field(description="range start (h:mm:ss.mmm)")
    end: str | None
    expected_seconds: float | None
    folder: str | None = Field(description="where Cubase proposes to export (<project folder>/Mixdown)")
    since: float | None = Field(description="pass it back to the confirm phase")
    files: list[ExportedFileOut] = Field(default_factory=list)
    solo: list[SoloChangeOut] = Field(
        default_factory=list,
        description="solo flags the start phase changed so only the given tracks are exported; confirm and cancel "
        "put them back",
    )
    solo_restored: bool | None = Field(default=None, description="every changed solo read back as before")
    verified: bool | None = None
    instructions: str | None = None
    notes: list[str] = Field(default_factory=list)


class ProjectFileOut(_Out):
    name: str
    size_bytes: int
    modified: str = Field(description="local time, YYYY-MM-DD HH:MM:SS")


class SaveOut(_Out):
    mode: Literal["save", "new_version"]
    dry_run: bool
    status: Literal["planned", "done", "fired", "awaiting_user"] = Field(
        description="'fired': requested but not verifiable (unknown project folder)"
    )
    folder: str | None = Field(description="project folder (deduced from the audio files Cubase has open)")
    files_before: list[ProjectFileOut] = Field(default_factory=list, description=".cpr files, newest first")
    saved: ProjectFileOut | None = Field(default=None, description="the .cpr written by this save")
    verified: bool | None = None
    instructions: str | None = None
    notes: list[str] = Field(default_factory=list)


class ImportOut(_Out):
    phase: Literal["start", "confirm"]
    status: Literal["planned", "awaiting_user", "done", "not_found"]
    dry_run: bool
    track: str
    position: str = Field(description="where the audio goes (h:mm:ss.mmm)")
    file: str | None = Field(description="the file to pick in the dialog, when given")
    expected_seconds: float | None = Field(description="duration of that file (afinfo)")
    since: float | None = Field(description="pass it back to the confirm phase")
    edges_found: list[str] = Field(default_factory=list, description="event edges at the start and end")
    copied_to_project: list[str] = Field(default_factory=list, description="new files in <project>/Audio")
    render: str | None = Field(default=None, description="the file is a Trackwright render: its provenance file")
    owned: bool | None = Field(
        default=None, description="confirm of a render: the track was recorded in state.json as the skill's"
    )
    verified: bool | None = None
    instructions: str | None = None
    notes: list[str] = Field(default_factory=list)


class SettingChange(_Out):
    setting: str
    before: bool | int | None
    requested: bool | int
    after: bool | int | None
    verified: bool | None


class ProjectSettingsOut(_Out):
    dry_run: bool
    changes: list[SettingChange]
    verified: bool | None
    notes: list[str] = Field(default_factory=list)


class PresetStepOut(_Out):
    dry_run: bool
    track: str
    slot: int
    plugin: str
    direction: Literal["next", "previous"]
    status: Literal["planned", "done", "awaiting_user"] = "planned"
    changed: dict[str, str] = Field(default_factory=dict, description="parameter: 'before -> after'")
    instructions: str | None = None
    verified: bool | None = Field(description="some parameter changed (the preset was applied)")
    notes: list[str] = Field(default_factory=list)
