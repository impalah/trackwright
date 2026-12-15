"""``core.final_checking``: the moments to listen to, merged, as properties (TW-1718, item 7)."""

from __future__ import annotations

import itertools

from hypothesis import given
from hypothesis import strategies as st

from trackwright.core.final_checking import merge_moments
from trackwright.core.models import QcMomentOut

moments = st.lists(
    st.builds(
        lambda at, why: QcMomentOut(at=f"{at:.3f}", at_seconds=at, why=why),
        st.floats(0, 600, allow_nan=False),
        st.sampled_from(["peak", "jump", "quiet", "loud"]),
    ),
    max_size=30,
)


@given(found=moments, within=st.floats(0.1, 5.0))
def test_merged_moments_are_ordered_apart_and_keep_every_reason(found: list[QcMomentOut], within: float) -> None:
    merged = merge_moments(found, within)
    times = [m.at_seconds for m in merged]
    assert times == sorted(times)
    assert all(b - a >= within for a, b in itertools.pairwise(times))
    assert len(merged) <= len(found)
    assert sum(m.why.count(";") + 1 for m in merged) == len(found)  # every reason kept, once
    assert set(times) <= {m.at_seconds for m in found}
    if found:
        assert merged[0].at_seconds == min(m.at_seconds for m in found)
