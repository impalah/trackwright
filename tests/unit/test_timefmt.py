"""``core.timefmt``: the times of Cubase's displays (TW-1718, T-08: they feed destructive range edits)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from trackwright.core.timefmt import format_seconds, parse_seconds


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("90", 90.0), ("75:00", 4500.0), ("1:59.999", 119.999), ("0:59:59", 3599.0), ("10:00:00", 36000.0),
     (" 0:00:01.5 ", 1.5)],
)  # fmt: skip
def test_valid_times(text: str, seconds: float) -> None:
    assert parse_seconds(text) == pytest.approx(seconds)


@pytest.mark.parametrize("text", ["1:75", "1:60", "0:99:99", "0:60:00", "٣", "1:٣٠", "1:3a", "", ":30", "1::30"])
def test_out_of_range_and_non_ascii_are_not_times(text: str) -> None:
    assert parse_seconds(text) is None


@given(st.integers(min_value=0, max_value=100 * 3_600_000))
def test_format_then_parse_round_trip(millis: int) -> None:
    """Every time Trackwright writes reads back as the same time, to the millisecond."""
    text = format_seconds(millis / 1000)
    parsed = parse_seconds(text)
    assert parsed is not None
    assert round(parsed * 1000) == millis


@given(st.floats(min_value=0, max_value=1e6, allow_nan=False))
def test_format_rounds_to_the_millisecond(seconds: float) -> None:
    parsed = parse_seconds(format_seconds(seconds))
    assert parsed is not None
    assert parsed == pytest.approx(seconds, abs=0.0005 + 1e-9)
