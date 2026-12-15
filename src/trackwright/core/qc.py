"""Final quality control of an episode file (TW-1611): read-only, against the delivery profiles.

One reading of the file gives everything: header (format, channels, rate, duration), BS.1770 loudness and
true peak with the short-term series, and the window levels for long pauses. Each result is one item:

- **check** (objective, pass or fail): codec, channels, sample rate, bit rate, file size, loudness and
  true peak against each target's published values (with the source), duration against the approved range;
- **warning** (worth a listen, never a failure): long pauses, silence at the start or end, level changes
  between sections, samples at full scale;
- **manual** (cannot be verified from a mixdown): tracks that must not be in it, metadata, content.

A value a platform does not publish is reported as such (``info``), never filled in. With ``report`` the
result is also written to ``Trackwright/reports/`` as JSON and Markdown (needs ``[workspace] enabled``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from trackwright.analysis import (
    Levels,
    Loudness,
    SilenceCriteria,
    decoded,
    find_silences,
    measure,
    measure_loudness,
    probe,
)
from trackwright.analysis.delivery import plan_delivery
from trackwright.analysis.qc import PCM, bitrate_kbps, codec_of, content_codec, level_changes, loudest_moment
from trackwright.core.analyzing import AnalyzingMixin, audio_source
from trackwright.core.models import DeliveryPlanOut, DeliveryProfileOut, QcItemOut, QcMomentOut, QcOut
from trackwright.core.profiling import ProfilesMixin
from trackwright.core.reading import ReadingMixin
from trackwright.core.tags import Channel
from trackwright.core.timefmt import format_seconds, parse_seconds
from trackwright.errors import PreconditionFailedError
from trackwright.workspace import atomic_write

FULL_SCALE_DBFS = -0.01
POST_FADER_SLOT = 7  # Stereo Out slots 7-8 are after the fader (TW-1612)
MAX_LISTED = 20
EDGE_LISTEN = 10.0  # seconds of the start and of the end to listen to


def _fmt(value: float | None, unit: str) -> str | None:
    return None if value is None else f"{value:g} {unit}"


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" + ("" if number == 1 else "s")


def merge_moments(moments: list[QcMomentOut], within: float = 1.0) -> list[QcMomentOut]:
    """In time order, with moments closer than ``within`` seconds joined into one (their reasons together)."""
    merged: list[QcMomentOut] = []
    for moment in sorted(moments, key=lambda m: m.at_seconds):
        if merged and moment.at_seconds - merged[-1].at_seconds < within:
            merged[-1] = merged[-1].model_copy(update={"why": f"{merged[-1].why}; {moment.why}"})
        else:
            merged.append(moment)
    return merged


def _source(profile: DeliveryProfileOut, field: str) -> str | None:
    return next((s.url for s in profile.sources if field in s.covers), None)


@dataclass(frozen=True, slots=True)
class _Clock:
    """Project time of a file time: the file's first sample is at ``origin``."""

    origin: float

    def text(self, seconds: float) -> str:
        return format_seconds(self.origin + seconds)

    def moment(self, seconds: float, why: str) -> QcMomentOut:
        return QcMomentOut(at=self.text(seconds), at_seconds=round(self.origin + seconds, 3), why=why)


BITRATE_TOLERANCE = 0.02


@dataclass(frozen=True, slots=True)
class _Measured:
    """What one reading of the file gave."""

    codec: str | None
    channels: int
    rate: int
    kbps: float | None
    size: int
    integrated: float | None
    true_peak: float | None


class _Target:
    """The checks of one delivery profile: one item per value the platform publishes."""

    def __init__(self, name: str, profile: DeliveryProfileOut) -> None:
        self.name, self.profile = name, profile
        self.items: list[QcItemOut] = []

    def check(self, item_id: str, title: str, *, ok: bool, measured: str | None, expected: str, field: str) -> None:
        self.items.append(
            QcItemOut(id=item_id, kind="check", status="pass" if ok else "fail", title=title, target=self.name,
                      measured=measured, expected=expected, source=_source(self.profile, field))
        )  # fmt: skip

    def info(self, item_id: str, title: str, measured: str | None, expected: str, field: str | None = None) -> None:
        self.items.append(
            QcItemOut(id=item_id, kind="check", status="info", title=title, target=self.name, measured=measured,
                      expected=expected, source=_source(self.profile, field) if field else None)
        )  # fmt: skip

    def format_checks(self, m: _Measured) -> None:
        p = self.profile
        if p.codecs:
            self.check("codec", "codec", ok=m.codec in p.codecs, measured=m.codec,
                       expected=" or ".join(p.codecs), field="codecs")  # fmt: skip
        layout = {1: "mono", 2: "stereo"}.get(m.channels)
        if p.channels:
            self.check("channels", "channels", ok=layout in p.channels, measured=layout or str(m.channels),
                       expected=" or ".join(p.channels), field="channels")  # fmt: skip
        if p.sample_rates:
            self.check("sample_rate", "sample rate", ok=m.rate in p.sample_rates, measured=f"{m.rate} Hz",
                       expected=" or ".join(f"{r} Hz" for r in p.sample_rates), field="sample_rates")  # fmt: skip
        if p.max_file_mb is not None:
            megabytes = round(m.size / 1e6, 1)
            self.check("file_size", "file size", ok=megabytes <= p.max_file_mb, measured=f"{megabytes:g} MB",
                       expected=f"<= {p.max_file_mb:g} MB", field="max_file_mb")  # fmt: skip
        self.bitrate_checks(m.kbps, layout)

    def bitrate_checks(self, kbps: float | None, layout: str | None = None) -> None:
        """Against the range for the file's channel layout when the platform gives one (TW-1711, D-13: Apple asks
        mono 64-128 and stereo 128-256 kbps), else against the overall range. Average bit rates of VBR files
        wander, hence a 2 % tolerance, stated in ``expected``."""
        p = self.profile
        if kbps is None:
            return
        by_layout = p.channel_bitrates_kbps.get(layout or "")
        low, high = (by_layout[0], by_layout[1]) if by_layout else (p.min_bitrate_kbps, p.max_bitrate_kbps)
        field = "channel_bitrates_kbps" if by_layout else None
        which = f" for {layout}" if by_layout else ""
        if low is not None:
            self.check("min_bitrate", f"bit rate (minimum{which})", ok=kbps >= low * (1 - BITRATE_TOLERANCE),
                       measured=f"{kbps:g} kbps", expected=f">= {low} kbps{which} (-2 %)",
                       field=field or "min_bitrate_kbps")  # fmt: skip
        if high is not None:
            self.check("max_bitrate", f"bit rate (maximum{which})", ok=kbps <= high * (1 + BITRATE_TOLERANCE),
                       measured=f"{kbps:g} kbps", expected=f"<= {high} kbps{which} (+2 %)",
                       field=field or "max_bitrate_kbps")  # fmt: skip
        if p.bitrate_kbps is not None and kbps < p.bitrate_kbps * 0.98:
            self.items.append(
                QcItemOut(id="bitrate", kind="warning", status="warn", title="bit rate under the recommended",
                          target=self.name, measured=f"{kbps:g} kbps", expected=f"{p.bitrate_kbps} kbps",
                          source=_source(p, "bitrate_kbps"))
            )  # fmt: skip

    def level_checks(self, m: _Measured) -> None:
        p = self.profile
        measured = _fmt(m.integrated, "LUFS") or "silence"
        if p.loudness_lufs is None:
            self.info("loudness", "integrated loudness", measured, "not published by the platform")
        elif p.loudness_tolerance_lu is None:
            self.info("loudness", "integrated loudness", measured,
                      f"{p.loudness_lufs:g} LUFS (no tolerance published)", "loudness_lufs")  # fmt: skip
        else:
            ok = m.integrated is not None and abs(m.integrated - p.loudness_lufs) <= p.loudness_tolerance_lu
            self.check("loudness", "integrated loudness", ok=ok, measured=measured,
                       expected=f"{p.loudness_lufs:g} ± {p.loudness_tolerance_lu:g} LUFS",
                       field="loudness_lufs")  # fmt: skip
        if p.true_peak_dbtp is None:
            self.info("true_peak", "true peak", _fmt(m.true_peak, "dBTP"), "not published by the platform")
        else:
            ok = m.true_peak is not None and m.true_peak <= p.true_peak_dbtp
            self.check("true_peak", "true peak", ok=ok, measured=_fmt(m.true_peak, "dBTP"),
                       expected=f"<= {p.true_peak_dbtp:g} dBTP", field="true_peak_dbtp")  # fmt: skip


def _warnings(
    levels: Levels, loud: Loudness, clock: _Clock, *, long_pause: float, jump_lu: float
) -> tuple[list[QcItemOut], list[QcMomentOut]]:
    """Long pauses, silence at the edges, level changes between sections and full-scale samples."""
    items: list[QcItemOut] = []
    moments: list[QcMomentOut] = []
    seconds = levels.seconds
    silences = find_silences(levels, SilenceCriteria(min_seconds=long_pause, padding_seconds=0.0))
    leading = [s for s in silences if s.digital and s.start <= levels.window]
    trailing = [s for s in silences if s.digital and s.end >= seconds - levels.window]
    for edge, title in ((leading, "silence at the start"), (trailing, "silence at the end")):
        items += [
            QcItemOut(id="edge_silence", kind="warning", status="warn", title=title,
                      measured=_fmt(round(s.seconds, 2), "s"), at=[clock.text(s.start)])
            for s in edge
        ]  # fmt: skip
    pauses = [s for s in silences if s not in leading and s not in trailing]
    if pauses:
        longest = sorted(pauses, key=lambda s: s.seconds, reverse=True)
        items.append(QcItemOut(id="long_pauses", kind="warning", status="warn",
                               title=f"{_count(len(pauses), 'pause')} of {long_pause:g} s or more",
                               measured=f"longest {longest[0].seconds:.1f} s",
                               at=[clock.text(s.start) for s in pauses[:MAX_LISTED]]))  # fmt: skip
        moments += [clock.moment(s.start, f"pause of {s.seconds:.1f} s") for s in longest[:5]]
    changes = level_changes(loud.short_term, loud.integrated_lufs, step=loud.step_seconds, jump_lu=jump_lu)[:MAX_LISTED]
    if changes:
        title = f"{_count(len(changes), 'level change')} of {jump_lu:g} LU or more between 10 s sections"
        items.append(QcItemOut(id="level_changes", kind="warning", status="warn", title=title,
                               measured=", ".join(f"{c.change_lu:+.1f} LU" for c in changes),
                               at=[clock.text(c.at) for c in changes]))  # fmt: skip
        moments += [clock.moment(c.at, f"level change {c.change_lu:+.1f} LU") for c in changes]
    if loud.sample_peak_dbfs >= FULL_SCALE_DBFS:
        items.append(QcItemOut(id="full_scale", kind="warning", status="warn",
                               title="samples at full scale (possible clipping)",
                               measured=_fmt(loud.sample_peak_dbfs, "dBFS")))  # fmt: skip
    return items, moments


MANUAL = (
    ("excluded_tracks", "tracks that must not be in the file (a guide track, a muted take) cannot be seen in a "
                        "mixdown: check the mute and solo of every track, or run podcast-session-audit"),
    ("metadata", "tags, artwork and chapters are not checked"),
    ("content", "content (ads, bleeps, the right version of the intro) is not checked: listen"),
)  # fmt: skip


class QualityMixin(ProfilesMixin, AnalyzingMixin, ReadingMixin):
    def final_qc(
        self,
        file: str,
        *,
        start: str = "0",
        expected_seconds: float | None = None,
        targets: list[str] | None = None,
        long_pause_seconds: float = 3.0,
        jump_lu: float = 6.0,
        report: bool = False,
    ) -> QcOut:
        self.policy.check_analysis()
        if report:
            self.policy.check_workspace()
        path = Path(file).expanduser()
        if not path.is_absolute():
            raise PreconditionFailedError("file must be an absolute path", code="BAD_REQUEST", details={"file": file})
        origin = parse_seconds(start)
        if origin is None:
            raise PreconditionFailedError("start looks like '2.5', '1:30' or '0:01:30.000'", code="BAD_TIME")
        if long_pause_seconds <= 0 or jump_lu <= 0:
            raise PreconditionFailedError("long_pause_seconds and jump_lu must be positive", code="BAD_REQUEST")
        profiles = self._qc_targets(targets)
        with decoded(path) as readable:
            info = probe(readable)
            self.policy.check_analysis(info.seconds)
            loud = measure_loudness(readable)
            levels = measure(readable)
        cache, folder = self._analysis_cache(path)
        source = audio_source(cache.identify(path), origin, info.seconds, folder)
        named, content = codec_of(path), content_codec(path)
        codec = content or named  # TW-1711: what the file is, not what its name says
        size = path.stat().st_size
        measured = _Measured(codec=codec, channels=info.channels, rate=info.rate,
                             kbps=bitrate_kbps(size, info.seconds, codec), size=size,
                             integrated=loud.integrated_lufs, true_peak=loud.true_peak_dbtp)  # fmt: skip
        clock = _Clock(origin)
        items = self._duration_check(info.seconds, expected_seconds, codec) + _extension_check(path, named, content)
        for name, profile in profiles.items():
            target = _Target(name, profile)
            target.format_checks(measured)
            target.level_checks(measured)
            items += target.items
        warnings, moments = _warnings(levels, loud, clock, long_pause=long_pause_seconds, jump_lu=jump_lu)
        items += warnings
        items += [QcItemOut(id=item_id, kind="manual", status="info", title=title) for item_id, title in MANUAL]
        moments.insert(0, clock.moment(0.0, "the start"))
        moments.append(clock.moment(max(0.0, info.seconds - EDGE_LISTEN), "the end"))
        loudest = loudest_moment(loud.short_term, step=loud.step_seconds)
        if loudest is not None:
            moments.append(clock.moment(loudest, "the loudest 3 s"))
        moments = merge_moments(moments)
        failed = sum(1 for i in items if i.status == "fail")
        checked = sum(1 for i in items if i.kind == "check" and i.status in ("pass", "fail"))
        verdict: Literal["pass", "fail", "no_checks"] = "fail" if failed else "pass" if checked else "no_checks"
        out = QcOut(
            file=str(path), format=info.format, subtype=info.subtype, codec=codec, sample_rate=info.rate,
            channels=info.channels, seconds=round(info.seconds, 4), bitrate_kbps=measured.kbps,
            integrated_lufs=loud.integrated_lufs, loudness_range_lu=loud.loudness_range_lu,
            true_peak_dbtp=loud.true_peak_dbtp, sample_peak_dbfs=loud.sample_peak_dbfs, targets=list(profiles),
            verdict=verdict, checked=checked, failed=failed,
            warnings=sum(1 for i in items if i.status == "warn"), items=items, moments=moments, source=source,
        )  # fmt: skip
        if not profiles:
            out.notes.append("no delivery targets: give 'targets' or set delivery.targets in a profile")
        if verdict == "no_checks":
            out.notes.append("nothing objective was checked: this is not a pass (give targets or expected_seconds)")
        if source.project_saved_after:
            out.notes.append("the project was saved after this file was written: export again if it changed")
        if report:
            out.report = self._write_report(path, out)
        return out

    # ------------------------------------------------------------------ the delivery plan (TW-1613)
    def delivery_plan(self, file: str, target: str, *, codec: str | None = None) -> DeliveryPlanOut:
        """What to set on Stereo Out to deliver ``file``'s mix to ``target``: read-only."""
        loud = self.measure_loudness(file)  # checks the policy; cached by hash (TW-1608)
        if loud.integrated_lufs is None or loud.true_peak_dbtp is None:
            raise PreconditionFailedError("the master is silent: nothing to deliver", code="BAD_AUDIO")
        profile = self._qc_targets([target])[target]
        chosen = codec or (profile.codecs[0] if profile.codecs else "wav")
        output = next((t for t in self.list_tracks(limit=128).tracks if t.type == "OutputChannel"), None)
        if output is None:
            raise PreconditionFailedError("no output channel found", code="NOT_FOUND")
        fader = self.get_parameter(output.track, "channel", Channel.VOLUME).parameter
        if fader.plain is None or fader.plain < -200:  # -oo
            raise PreconditionFailedError(f"the {output.name} fader is at -oo: set it first", code="BAD_REQUEST")
        plan = plan_delivery(
            measured_lufs=loud.integrated_lufs, measured_true_peak=loud.true_peak_dbtp, fader_now_db=fader.plain,
            target_lufs=profile.loudness_lufs, tolerance_lu=profile.loudness_tolerance_lu,
            ceiling_dbtp=profile.true_peak_dbtp, codec=chosen,
        )  # fmt: skip
        out = DeliveryPlanOut(
            target=target, codec=chosen, target_lufs=plan.target_lufs, tolerance_lu=plan.tolerance_lu,
            ceiling_dbtp=plan.ceiling_dbtp,
            source=_source(profile, "loudness_lufs") or _source(profile, "true_peak_dbtp"),
            master=loud.file, measured_lufs=plan.measured_lufs, measured_true_peak=plan.measured_true_peak,
            stereo_out=output.name, fader_now_db=plan.fader_now_db, gain_db=plan.gain_db, fader_db=plan.fader_db,
            reachable=plan.reachable, predicted_lufs=plan.predicted_lufs,
            predicted_true_peak=plan.predicted_true_peak, limiter=plan.limiter, threshold_db=plan.threshold_db,
            peak_reduction_db=plan.peak_reduction_db, limiter_slot=None, limiter_in_slot=None,
            warnings=plan.warnings,
        )  # fmt: skip
        self._place_limiter(output.track, out)
        if codec is None and profile.codecs:
            out.notes.append(f"delivering as {chosen}, the first codec {target} lists; give codec for another")
        if loud.source is not None and loud.source.project_saved_after:
            out.notes.append("the project was saved after the master was exported: export it again if it changed")
        return out

    def _place_limiter(self, output: str, out: DeliveryPlanOut) -> None:
        """Where a ceiling would go: a post-fader slot (7, 8), reusing a limiter already there."""
        slots = self.list_inserts(output).slots
        limiting = ("limiter", "maximizer")
        for slot in slots[:6]:
            name = slot.plugin.name if slot.plugin else ""
            if any(word in name.lower() for word in limiting):
                out.notes.append(
                    f"{name} in slot {slot.index} is before the fader (TW-1612): it is no ceiling once the fader "
                    "raises the level"
                )
        post = [s for s in slots if s.index >= POST_FADER_SLOT]
        existing = next(
            (s for s in post if s.plugin and any(w in s.plugin.name.lower() for w in limiting)), None
        )  # fmt: skip
        free = next((s for s in post if s.empty), None)
        chosen = existing or free
        if chosen is not None:
            out.limiter_slot = chosen.index
            out.limiter_in_slot = chosen.plugin.name if chosen.plugin else None
        elif out.limiter:
            out.warnings.append("slots 7 and 8 are taken by other plugins: free one for the limiter")

    @staticmethod
    def _duration_check(seconds: float, expected: float | None, codec: str | None) -> list[QcItemOut]:
        if expected is None:
            return []
        tolerance = 0.01 if codec in PCM else 0.1  # MP3/AAC add encoder padding (TW-1601: +75 ms)
        ok = abs(seconds - expected) <= tolerance
        return [QcItemOut(id="duration", kind="check", status="pass" if ok else "fail",
                          title="duration of the approved range", measured=_fmt(round(seconds, 3), "s"),
                          expected=f"{expected:g} s ± {tolerance:g}")]  # fmt: skip

    def _qc_targets(self, targets: list[str] | None) -> dict[str, DeliveryProfileOut]:
        if targets is None:
            return {d.name: d for d in self.profile("resolve").delivery}
        available = {d.name: d for d in self.profile("delivery").delivery}
        unknown = [t for t in targets if t not in available]
        if unknown:
            raise PreconditionFailedError(
                f"unknown delivery profiles: {unknown}", code="BAD_REQUEST", details={"known": sorted(available)}
            )
        return {t: available[t] for t in targets}

    def _write_report(self, path: Path, out: QcOut) -> list[str]:
        _space, reports = self.workspace_for_write("reports")
        if not reports.is_dir():
            raise PreconditionFailedError(
                "the workspace has no reports/ folder: create it with cubase_workspace (action 'init')",
                code="NO_WORKSPACE",
                details={"path": str(reports)},
            )
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        json_path, md_path = _reserve_report(reports, f"qc-{path.stem}-{stamp}")
        out.report = [str(json_path), str(md_path)]
        atomic_write(json_path, (out.model_dump_json(indent=2) + "\n").encode("utf-8"))
        atomic_write(md_path, report_markdown(out).encode("utf-8"))
        return out.report


def _extension_check(path: Path, named: str | None, content: str | None) -> list[QcItemOut]:
    """A file whose name says one format and whose content is another (TW-1711: a WAV renamed .mp3)."""
    if content is None or named is None or content == named:
        return []
    return [QcItemOut(id="extension", kind="check", status="fail", title="file extension matches content",
                      measured=f"{content} content", expected=f"{named} ({path.suffix})")]  # fmt: skip


def _reserve_report(folder: Path, base: str) -> tuple[Path, Path]:
    """Two new names, never an existing report (TW-1707, D-17: two QCs in the same second replaced the first).
    The JSON name is created exclusively, so a concurrent QC takes the next number."""
    for n in range(1, 1000):
        stem = base if n == 1 else f"{base}-{n}"
        json_path, md_path = folder / f"{stem}.json", folder / f"{stem}.md"
        if md_path.exists():
            continue
        try:
            os.close(os.open(json_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o644))
        except FileExistsError:
            continue
        return json_path, md_path
    raise PreconditionFailedError(f"too many reports named {base}", code="BAD_WORKSPACE")


def report_markdown(out: QcOut) -> str:
    """A human-readable report of a final QC (English; the skill translates it in the conversation)."""
    lines = [
        f"# Final QC: {Path(out.file).name}",
        "",
        f"- **Verdict:** {out.verdict} ({out.checked} checked, {out.failed} failed, {out.warnings} warnings)",
        f"- **File:** `{out.file}`" + (f" (SHA-256 `{out.source.sha256[:16]}…`)" if out.source else ""),
        f"- **Format:** {out.format} {out.subtype}, {out.codec or '?'}, {out.sample_rate} Hz, {out.channels} ch, "
        f"{out.seconds:g} s" + (f", {out.bitrate_kbps:g} kbps" if out.bitrate_kbps else ""),
        f"- **Loudness:** {out.integrated_lufs} LUFS integrated, LRA {out.loudness_range_lu} LU, true peak "
        f"{out.true_peak_dbtp} dBTP",
        f"- **Targets:** {', '.join(out.targets) or 'none'}",
        "",
    ]
    for kind, heading in (("check", "Checks"), ("warning", "Warnings"), ("manual", "To check by hand")):
        rows = [i for i in out.items if i.kind == kind]
        if not rows:
            continue
        lines += [
            f"## {heading}",
            "",
            "| Status | Item | Target | Measured | Expected | At |",
            "|---|---|---|---|---|---|",
        ]
        for i in rows:
            where = ", ".join(i.at[:5]) + (" …" if len(i.at) > 5 else "")
            expected = f"[{i.expected}]({i.source})" if i.source and i.expected else (i.expected or "")
            cells = (i.status, i.title, i.target or "", i.measured or "", expected, where)
            lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
        lines.append("")
    lines += ["## Listen at", ""] + [f"- {m.at}: {m.why}" for m in out.moments] + [""]
    if out.notes:
        lines += ["## Notes", ""] + [f"- {n}" for n in out.notes]
    return "\n".join(lines).rstrip() + "\n"
