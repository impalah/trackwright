"""Podcast tools: workspace, renders, profiles, edges, final QC, delivery, transitions, effects, leveling, voice."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from trackwright.core.models.common import _Out
from trackwright.jsontypes import JsonObject


class WorkspaceOut(_Out):
    action: Literal["status", "init", "record", "forget", "credits"]
    dry_run: bool
    enabled: bool = Field(description="[workspace] enabled: skills may write the folder")
    status: Literal["unknown_project", "absent", "planned", "created", "exists", "recorded", "forgotten", "written"]
    project_folder: str | None = None
    path: str | None = Field(default=None, description="<project folder>/Trackwright")
    exists: bool = False
    missing: list[str] = Field(default_factory=list, description="folders 'init' would create (relative paths)")
    created: list[str] = Field(default_factory=list)
    has_state: bool = False
    owned: dict[str, int] = Field(default_factory=dict, description="items recorded in state.json, by skill:kind")
    items: list[JsonObject] = Field(default_factory=list, description="status: the items of state.json (first 200)")
    before: JsonObject | None = Field(default=None, description="record/forget: the item recorded under kind and key")
    after: JsonObject | None = Field(default=None, description="record: the item as it will be recorded")
    has_profile: bool = False
    profile: dict[str, str | int | None] | None = None
    credits: list[JsonObject] = Field(
        default_factory=list, description="credits: every licensed sound recorded, its credit and where it is used"
    )
    credits_file: str | None = Field(default=None, description="credits: Trackwright/credits.md")
    notes: list[str] = Field(default_factory=list)


class RenderItemOut(_Out):
    file: str = Field(description="absolute path of the render")
    provenance: str = Field(description="its provenance file (.json)")
    skill: str
    run: str
    process: str
    parameters: JsonObject
    position: str = Field(description="project time of its first sample: import it there")
    position_seconds: float
    seconds: float
    sample_rate: int
    channels: int
    peak_dbfs: float | None
    replaces: str | None = Field(description="the track it replaces (to mute after the import)")
    source: str
    imported_on: str | None = Field(default=None, description="uid of the track it was imported on (state.json)")
    track_present: bool | None = Field(default=None, description="that track is still in the project")
    problems: list[str] = Field(default_factory=list, description="render or source changed, source gone")


class RenderOut(_Out):
    action: Literal["render", "list"]
    dry_run: bool
    status: Literal["planned", "done", "listed"]
    workspace: str | None = Field(default=None, description="<project folder>/Trackwright")
    render: RenderItemOut | None = Field(default=None, description="render: what was (or would be) written")
    renders: list[RenderItemOut] = Field(default_factory=list, description="list: the workspace's renders")
    instructions: str | None = None
    notes: list[str] = Field(default_factory=list)


class DeliverySourceOut(_Out):
    url: str
    retrieved: str
    covers: list[str]
    quote: str


class DeliveryProfileOut(_Out):
    name: str
    origin: Literal["built-in", "show/episode"]
    title: str
    loudness_lufs: float | None
    loudness_tolerance_lu: float | None
    true_peak_dbtp: float | None
    normalizes: bool | None
    normalization_lufs: float | None
    codecs: list[str]
    channels: list[str]
    sample_rates: list[int]
    bitrate_kbps: int | None
    min_bitrate_kbps: int | None
    max_bitrate_kbps: int | None
    channel_bitrates_kbps: dict[str, list[int]] = Field(
        default_factory=dict, description="[minimum, maximum] kbps by channel layout (mono, stereo)"
    )
    max_file_mb: float | None
    requirement: str
    notes: str
    sources: list[DeliverySourceOut] = Field(description="where every value comes from")


class ProfileOut(_Out):
    action: Literal["resolve", "shows", "delivery", "write_show", "write_episode"]
    dry_run: bool
    status: Literal["read", "planned", "written"]
    shows_dir: str = Field(description="where show profiles live")
    show: str | None = None
    show_path: str | None = None
    episode_path: str | None = Field(default=None, description="<project>/Trackwright/profile.toml")
    settings: JsonObject | None = Field(default=None, description="resolve: built-in < show < episode")
    episode: JsonObject | None = Field(
        default=None,
        description="resolve: the episode profile as stored (start from it to write_episode, so the show's "
        "values are not copied into the episode)",
    )
    origins: dict[str, str] = Field(default_factory=dict, description="resolve: dotted setting -> layer")
    protected: list[JsonObject] = Field(default_factory=list, description="resolve: the episode's protected ranges")
    delivery: list[DeliveryProfileOut] = Field(
        default_factory=list, description="resolve: the targets; delivery: every profile available"
    )
    shows: list[str] = Field(default_factory=list, description="shows: the show profiles found")
    before: str | None = Field(default=None, description="write: the file now (null if new)")
    before_sha256: str | None = Field(
        default=None, description="write: SHA-256 of the file now (of nothing if new); pass it to the write"
    )
    after: str | None = Field(default=None, description="write: the file as it would be written")
    changed: bool | None = None
    notes: list[str] = Field(default_factory=list)


class AudioSourceOut(_Out):
    """Which audio an analysis measured (TW-1608): its numbers hold for this version of the file only."""

    file: str
    size_bytes: int
    modified: str = Field(description="file modification time (UTC, ISO 8601)")
    sha256: str
    start: str = Field(description="project time of the file's first sample")
    end: str = Field(description="project time of its last sample")
    start_seconds: float
    end_seconds: float
    project_saved_after: bool | None = Field(
        description="the project file (.cpr) was saved after this file was written: if the project changed "
        "(cuts, processing, automation), export again; null when unknown. Unsaved changes cannot be seen."
    )


AnalysisCacheState = Literal["hit", "stored", "off"]


class TrackEdgesOut(_Out):
    track: str
    track_uid: str
    start: str = Field(description="where the probe started (project time)")
    end: str | None = Field(description="where it stopped looking; null = to the last edge")
    edges: list[str] = Field(description="event edges (starts and ends together), in order, h:mm:ss.mmm")
    edges_seconds: list[float]
    first: str | None = Field(description="the first edge: where the track's audio starts (but see notes)")
    last: str | None = Field(description="the last edge: where it ends")
    complete: bool = Field(description="every edge up to end (or the last one) was found")
    notes: list[str] = Field(default_factory=list)


class QcItemOut(_Out):
    id: str = Field(description="what was checked, e.g. loudness, true_peak, codec, long_pauses")
    kind: Literal["check", "warning", "manual"] = Field(
        description="check: objective, against a target; warning: worth a listen; manual: cannot be verified here"
    )
    status: Literal["pass", "fail", "warn", "info"]
    title: str
    target: str | None = Field(default=None, description="the delivery profile it was checked against")
    measured: str | None = None
    expected: str | None = None
    source: str | None = Field(default=None, description="the platform's page the expected value comes from")
    at: list[str] = Field(default_factory=list, description="project times concerned (h:mm:ss.mmm)")


class QcMomentOut(_Out):
    at: str = Field(description="project time to listen at")
    at_seconds: float
    why: str


class QcOut(_Out):
    file: str
    format: str
    subtype: str
    codec: str | None = Field(
        description="wav, mp3, aac, flac…: from the file's content when it can be read, else from the extension"
    )
    sample_rate: int
    channels: int
    seconds: float
    bitrate_kbps: float | None = Field(description="average, for compressed files (size over duration)")
    integrated_lufs: float | None
    loudness_range_lu: float | None
    true_peak_dbtp: float | None
    sample_peak_dbfs: float | None
    targets: list[str] = Field(description="the delivery profiles checked against")
    verdict: Literal["pass", "fail", "no_checks"] = Field(
        description="fail when any objective check failed; no_checks when none passed or failed (no targets)"
    )
    checked: int = Field(default=0, description="objective checks that passed or failed")
    failed: int
    warnings: int
    items: list[QcItemOut]
    moments: list[QcMomentOut] = Field(description="where to listen, in project time")
    source: AudioSourceOut | None = None
    report: list[str] = Field(default_factory=list, description="the report files written (JSON and Markdown)")
    notes: list[str] = Field(default_factory=list)


class DeliveryPlanOut(_Out):
    target: str = Field(description="the delivery profile")
    codec: str = Field(description="the format to deliver: mp3, aac, wav…")
    target_lufs: float | None
    tolerance_lu: float | None
    ceiling_dbtp: float | None
    source: str | None = Field(description="the platform's page for the loudness and the ceiling")
    master: str = Field(description="the measured master (an export of the mix)")
    measured_lufs: float
    measured_true_peak: float
    stereo_out: str = Field(description="the output channel the plan acts on")
    fader_now_db: float
    gain_db: float = Field(description="change to the Stereo Out fader")
    fader_db: float = Field(description="the fader setting to apply (at most +6.02 dB)")
    reachable: bool = Field(description="the target is within the fader's range")
    predicted_lufs: float
    predicted_true_peak: float = Field(description="of the delivered file before any limiter (encoding included)")
    limiter: bool = Field(description="a limiter is needed to keep the ceiling")
    threshold_db: float | None = Field(description="its threshold: ceiling minus intersample and encoding margins")
    peak_reduction_db: float | None
    limiter_slot: int | None = Field(description="post-fader slot (7 or 8) for it: free, or holding a limiter")
    limiter_in_slot: str | None = Field(description="the plugin already in that slot, if any")
    warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class TransitionPlanOut(_Out):
    at: float = Field(description="the time asked for (project seconds)")
    pause_start: float = Field(description="end of the last phrase before the pause")
    pause_end: float | None = Field(description="start of the next phrase (null: no more speech)")
    start: float = Field(description="where the stinger goes (project seconds)")
    start_time: str
    end: float = Field(description="where its audible tail ends")
    fits: bool
    overlap: float = Field(description="seconds the tail would run into the next phrase (with post_gap); 0 fits")
    stinger_seconds: float = Field(description="the file's length")
    audible_seconds: float = Field(description="where its sound really ends (above -60 dBFS)")
    sample_rate: int
    options: list[str] = Field(default_factory=list, description="when it does not fit: what can be done")
    preview: list[float] = Field(description="a range to preview (project seconds): last phrase to next one")
    notes: list[str] = Field(default_factory=list)


class EffectOverlapOut(_Out):
    file: str = Field(description="the earlier effect's render")
    start: float
    end: float
    track_uid: str | None = Field(description="the track it was imported on (same track: the events overlap)")


class EffectPlanOut(_Out):
    start: float = Field(description="where the effect goes (project seconds), as the user approved it")
    start_time: str
    end: float = Field(description="where its sound ends (audible length, not the file's)")
    effect_seconds: float
    audible_seconds: float
    sample_rate: int
    effect_level_db: float = Field(description="RMS over the part where it sounds (dBFS)")
    speech_level_db: float | None = Field(description="the voice's typical level (with voice_file)")
    under_speech: list[list[float]] = Field(default_factory=list, description="speech it lands on (seconds)")
    under_speech_seconds: float = 0.0
    relative_db: float | None = Field(description="the level wanted against the voice (starting value)")
    suggested_gain_db: float | None = Field(description="gain_db for cubase_render so the effect sits there")
    overlaps: list[EffectOverlapOut] = Field(default_factory=list, description="this skill's earlier effects")
    preview: list[float]
    notes: list[str] = Field(default_factory=list)


class LevelSegmentOut(_Out):
    start: float
    end: float
    speech_seconds: float
    loudness_lufs: float | None
    deviation_db: float | None = Field(description="against the voice's loudness")
    segment_gain_db: float = Field(description="the segment's own correction (the excess over the tolerance)")
    gain_db: float = Field(description="total: the voice's gain plus the segment's, bounded")
    reason: str


class LevelVoiceOut(_Out):
    name: str
    file: str
    start: float
    loudness_lufs: float | None = Field(description="speech-gated: measured over its speech only")
    voice_gain_db: float
    segments_total: int
    corrected: int = Field(description="segments with their own correction")
    bounded: int = Field(description="segments whose gain hit max_gain_db")
    gain_range_db: list[float] = Field(description="lowest and highest total gain")
    segments: list[LevelSegmentOut] = Field(default_factory=list, description="paged with offset and limit")
    compare: list[list[float]] = Field(
        default_factory=list, description="fragments to compare before and after (project seconds)"
    )
    level: dict[str, Any] = Field(description="the 'level' object for cubase_render (process 'level')")


class LevelingPlanOut(_Out):
    target_lufs: float | None = Field(description="the speech loudness every voice is brought towards")
    parameters: dict[str, float | None]
    voices: list[LevelVoiceOut]
    notes: list[str] = Field(default_factory=list)


class VoiceFindingOut(_Out):
    problem: Literal["spectrum", "hum", "noise", "plosives", "clicks", "sibilance", "reverb"]
    detected: bool
    severity: Literal["none", "mild", "moderate", "strong"]
    confidence: float = Field(description="0..1: how much the data supports the finding, not how bad it is")
    measures: dict[str, float | str | None]
    times: list[float] = Field(default_factory=list, description="where to listen (project seconds), strongest first")
    note: str


class VoiceDiagnosticsOut(_Out):
    file: str
    start: float
    seconds: float
    sample_rate: int
    speech_seconds: float
    findings: list[VoiceFindingOut]
    notes: list[str] = Field(default_factory=list)
