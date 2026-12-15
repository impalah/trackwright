"""Podcast tools on audio files: ducking, previews, music, library, speech, loudness and silences."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from trackwright.core.models.common import ProjectSpan, _Out
from trackwright.core.models.podcast import AnalysisCacheState, AudioSourceOut


class DuckSpanOut(ProjectSpan):
    start: str = Field(description="the music is at depth_db from here (the first word)")
    end: str = Field(description="to here (the end of the hold)")
    depth_db: float
    fall_from: float = Field(description="where the music starts going down (project seconds)")
    rise_to: float = Field(description="where it is back at full level")


class DuckMomentOut(_Out):
    at: float = Field(description="project seconds")
    why: str
    music_db: float | None = Field(default=None, description="with music_file: the music's level around it")


class DuckingPlanOut(_Out):
    parameters: dict[str, float]
    changed: list[list[float]] | None = Field(
        default=None, description="with previous: the spans (project seconds) where the edit changes the music"
    )
    moments: list[DuckMomentOut] = Field(
        default_factory=list, description="where to preview: each page span's first word and its recovery"
    )
    speech_regions: int = Field(description="speech regions found in the voice export")
    protected: list[list[float]] = Field(description="protected ranges kept at full level (project seconds)")
    total: int = Field(description="ducked spans")
    ducked_seconds: float
    spans: list[DuckSpanOut] = Field(description="paged with offset and limit")
    points: int = Field(description="points of the gain envelope")
    notes: list[str] = Field(default_factory=list)


class PreviewOut(_Out):
    dry_run: bool
    status: Literal["planned", "done"]
    file: str = Field(description="the preview file (Trackwright/previews/), to listen to")
    start: str = Field(description="project time of its first sample")
    end: str
    seconds: float
    sources: list[str] = Field(description="the files mixed, with their gain")
    levels_db: list[float | None] = Field(
        default_factory=list, description="each source's RMS level in the range (null: no audio there)"
    )
    peak_dbfs: float | None = None
    notes: list[str] = Field(default_factory=list)


class LoopOut(_Out):
    start: float = Field(description="seconds in the file: where the two passes agree best")
    end: float
    seconds: float
    bars: int | None = Field(description="whole bars of 4 beats; null without a usable beat")
    score: float = Field(description="0..1: how invisible the jump from end back to start is (timbre and harmony)")
    crossfade: float = Field(description="suggested crossfade at the seam, seconds (0: none needed)")


class EndingOut(_Out):
    start: float = Field(description="where the ending (the last phrase before the fall) starts, seconds")
    tail: float = Field(description="where the level starts falling for good")
    end: float = Field(description="the last moment with sound (above -60 dBFS)")


class MusicAnalysisOut(_Out):
    file: str
    sample_rate: int
    channels: int
    seconds: float
    bpm: float | None = Field(description="estimated tempo")
    tempo_confidence: float = Field(description="0..1; under 0.3 there is no usable beat")
    beats: int = Field(description="number of beats found")
    first_beat: float | None
    loops: list[LoopOut] = Field(description="loop candidates before the ending, best seams first")
    ending: EndingOut | None
    source: AudioSourceOut | None = None
    cache: AnalysisCacheState = "off"
    notes: list[str] = Field(default_factory=list)


class LibraryItemOut(_Out):
    file: str
    title: str
    kind: str
    seconds: float | None = Field(description="null when the header cannot be read (AAC)")
    license: str
    license_url: str
    source: str
    attribution: str = Field(description="the credit to give (empty: none asked)")
    allowed_uses: list[str]
    restrictions: str
    tags: list[str]


class LibraryOut(_Out):
    action: Literal["search", "check"]
    folders: list[str]
    total: int = Field(description="licensed sounds found (search: matching)")
    items: list[LibraryItemOut] = Field(default_factory=list, description="paged with offset and limit")
    no_sidecar: list[str] = Field(default_factory=list, description="check: sounds without a .toml sidecar")
    invalid: dict[str, str] = Field(default_factory=dict, description="check: sidecars that cannot be used, why")
    orphan_sidecars: list[str] = Field(default_factory=list, description="check: sidecars without their sound")
    missing_folders: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class SpeechRegionOut(ProjectSpan):
    seconds: float
    level_db: float = Field(description="mean level of the speech band (dBFS)")
    confidence: float = Field(description="0..1, how far above the noise floor (30 dB or more is 1)")


class SpeechOut(_Out):
    file: str
    sample_rate: int
    channels: int
    seconds: float
    start: str = Field(description="project time of the file's first sample")
    start_seconds: float
    noise_floor_db: float | None = Field(description="speech band, 10th percentile; null for a silent file")
    on_threshold_db: float | None
    off_threshold_db: float | None
    contrast_db: float | None = Field(description="90th minus 10th percentile; under on_db no clear speech")
    speech_level_db: float | None = Field(description="typical speech level (duration-weighted median)")
    faint_dropped: int = Field(description="fragments dropped for being faint_db below the typical speech level")
    criteria: dict[str, float]
    total: int = Field(description="number of speech regions")
    speech_seconds: float
    regions: list[SpeechRegionOut] = Field(description="in project seconds, ordered; paged with offset and limit")
    source: AudioSourceOut | None = Field(default=None, description="the file measured and its project range")
    cache: AnalysisCacheState = Field(
        default="off", description="hit: from Trackwright/analysis/; stored: computed and cached; off: no cache"
    )
    notes: list[str] = Field(default_factory=list)


class LoudnessOut(_Out):
    file: str
    format: str
    subtype: str
    sample_rate: int
    channels: int
    seconds: float
    integrated_lufs: float | None = Field(description="BS.1770 integrated loudness (gated); null for silence")
    momentary_max_lufs: float | None = Field(description="loudest 400 ms block")
    short_term_max_lufs: float | None = Field(description="loudest 3 s window")
    loudness_range_lu: float | None = Field(description="EBU Tech 3342 loudness range; null under ~3 s")
    sample_peak_dbfs: float | None
    true_peak_dbtp: float | None = Field(description="peak of the signal oversampled 4x")
    source: AudioSourceOut | None = Field(default=None, description="the file measured and its project range")
    cache: AnalysisCacheState = Field(
        default="off", description="hit: from Trackwright/analysis/; stored: computed and cached; off: no cache"
    )
    notes: list[str] = Field(default_factory=list)


class SilenceOut(ProjectSpan):
    start: str = Field(description="project time, h:mm:ss.mmm (padding already applied)")
    seconds: float
    level_db: float | None = Field(description="mean level of the span in dBFS; null for exact digital silence")
    digital: bool = Field(description="the whole span is digital silence, under -120 dBFS (no audio there)")


class AnalysisOut(_Out):
    file: str
    format: str
    subtype: str = Field(description="sample format, e.g. FLOAT, PCM_24")
    sample_rate: int
    channels: int
    seconds: float = Field(description="duration of the file")
    start: str = Field(description="project time of the file's first sample (the export's left locator)")
    start_seconds: float
    noise_floor_db: float | None = Field(description="10th percentile of 20 ms levels, digital silence excluded")
    threshold_db: float | None = Field(description="threshold used; null when only digital silence counted")
    quiet_sound_db: float | None = Field(
        description="10th percentile of the levels above the threshold: the quietest part of the sound (soft "
        "speech); a noise gate threshold belongs between noise_floor_db and this value"
    )
    sound_db: float | None = Field(description="median level above the threshold: the typical level of the sound")
    peak_db: float | None
    rms_db: float | None = Field(description="RMS of the whole file")
    criteria: dict[str, float | None]
    total: int = Field(description="number of silences found")
    total_seconds: float = Field(description="their total duration")
    silences: list[SilenceOut] = Field(description="in project seconds, ordered; paged with offset and limit")
    source: AudioSourceOut | None = Field(default=None, description="the file measured and its project range")
    cache: AnalysisCacheState = Field(
        default="off", description="hit: from Trackwright/analysis/; stored: computed and cached; off: no cache"
    )
    notes: list[str] = Field(default_factory=list)
