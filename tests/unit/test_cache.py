"""``analysis.cache``: keys that tell every input apart, as a property (TW-1718, item 7)."""

from __future__ import annotations

from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from trackwright.analysis.cache import ANALYSIS_VERSIONS, cache_key

values = st.none() | st.booleans() | st.integers(-5, 5) | st.floats(-10, 10, allow_nan=False) | st.text(max_size=4)
inputs = st.tuples(
    st.sampled_from(sorted(ANALYSIS_VERSIONS)),
    st.text("0123456789abcdef", min_size=4, max_size=4),
    st.dictionaries(st.sampled_from(["start", "end", "limit", "top"]), values, max_size=3),
)


@given(a=inputs, b=inputs)
def test_different_inputs_have_different_keys(
    a: tuple[str, str, dict[str, Any]], b: tuple[str, str, dict[str, Any]]
) -> None:
    same_input = a[0] == b[0] and a[1] == b[1] and _canonical(a[2]) == _canonical(b[2])
    assert (cache_key(*a) == cache_key(*b)) == same_input
    assert cache_key(*a).startswith(f"{a[0]}-")


def _canonical(parameters: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """Python's == takes 1, 1.0 and True for one value, and 0.0 for -0.0; the key tells them apart."""
    return {k: (type(v).__name__, repr(v)) for k, v in parameters.items()}
