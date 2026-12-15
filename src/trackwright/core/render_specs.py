"""What a render is asked to make: a music bed (TW-1617) or a clip (TW-1619), validated before any audio is read
(TW-1723: moved out of ``rendering``)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trackwright.analysis.bed import Curve
from trackwright.errors import PreconditionFailedError
from trackwright.jsontypes import JsonObject


class BedSpec(BaseModel):
    """A bed of a given length from a music file (TW-1617): intro, the loop repeated, the ending."""

    model_config = ConfigDict(extra="forbid")

    loop_start: float = Field(ge=0, description="seconds in the music file")
    loop_end: float = Field(gt=0)
    ending_start: float | None = Field(
        default=None, ge=0, description="jump to this ending; null: the last pass carries on to the end of the file"
    )
    target_seconds: float = Field(
        gt=0, le=3 * 3600,
        description="the bed's length; never exceeded (music longer than it is cut there with a fade out)",
    )  # fmt: skip
    crossfade: float = Field(
        default=0.1, ge=0, le=4, description="seconds after every seam: the next piece fades in over the music "
        "that followed the previous one; shorter than the loop",
    )  # fmt: skip
    curve: Curve = Field(
        default="equal_gain",
        description="crossfade curve: equal_gain (no level bump where the loop lines up) or equal_power",
    )
    align: bool = Field(
        default=False, description="line loop_end up with loop_start by correlation (a region the user marked)"
    )
    sample_rate: int | None = Field(
        default=None,
        ge=8000,
        le=192000,
        description="resample the bed to this rate (the project's: Cubase would copy a file at another rate)",
    )
    licence_confirmed: str | None = Field(
        default=None, min_length=1,
        description="for a library file without a valid sidecar: the licence the user confirmed (recorded)",
    )  # fmt: skip


class ClipSpec(BaseModel):
    """A stinger or an effect made ready to place (TW-1619): cut, fades, the project's rate; gain_db applies."""

    model_config = ConfigDict(extra="forbid")

    trim_end: float | None = Field(default=None, gt=0, description="cut at this second of the file")
    fade_in: float = Field(default=0.0, ge=0, le=30)
    fade_out: float = Field(default=0.0, ge=0, le=30, description="ends at the (new) end")
    sample_rate: int | None = Field(default=None, ge=8000, le=192000)
    licence_confirmed: str | None = Field(
        default=None, min_length=1,
        description="for a library file without a valid sidecar: the licence the user confirmed (recorded)",
    )  # fmt: skip


def parse_clip(raw: JsonObject | None) -> ClipSpec:
    try:
        return ClipSpec.model_validate(raw or {})
    except ValidationError as exc:
        raise PreconditionFailedError("not a valid clip", code="BAD_REQUEST",
                                      details={"reason": str(exc)[:500]}) from exc  # fmt: skip


def parse_bed(raw: JsonObject | None) -> BedSpec:
    if raw is None:
        raise PreconditionFailedError("give the bed (loop_start, loop_end, ending_start, target_seconds)",
                                      code="BAD_REQUEST")  # fmt: skip
    try:
        bed = BedSpec.model_validate(raw)
    except ValidationError as exc:
        raise PreconditionFailedError("not a valid bed", code="BAD_REQUEST",
                                      details={"reason": str(exc)[:500]}) from exc  # fmt: skip
    if bed.loop_end <= bed.loop_start:
        raise PreconditionFailedError("loop_end must be after loop_start", code="BAD_REQUEST")
    if bed.ending_start is not None and bed.ending_start < bed.loop_end:
        raise PreconditionFailedError("the ending must start after the loop ends", code="BAD_REQUEST")
    if bed.crossfade >= bed.loop_end - bed.loop_start - 1e-9:  # TW-1714 (A-02)
        raise PreconditionFailedError("the loop must be longer than its crossfade", code="BAD_REQUEST")
    return bed
