"""How long the service waits for Cubase (TW-1722, X-04): every wait of the tools in one place.

The layers below the service keep their own named limits, because they must not import ``core``:
``host.MIN_WRITE_BUDGET`` (the least time a write may start with), ``bridge.READ_TIMEOUT`` (an IPC client's
request line), ``launcher.SUBPROCESS_TIMEOUT`` and ``launcher.BUSY_PROBES``; the request timeouts themselves are
``[bridge] request_timeout`` and ``write_timeout`` in the configuration.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Timing:
    settle: float = 1.0
    """Re-reading after a write until Cubase shows its effect (values arriving through callbacks lag a little)."""
    controls: float = 3.0
    """At least this long for the automation controls to follow a selection (TW-1616)."""
    stall: float = 2.0
    """A recording pass stops once the cursor has not moved for this long (the user pressed Stop)."""
    record_start: float = 10.0
    """A recording pass may take this long to start, plus ``seconds_per_beat`` for each beat it covers."""
    seconds_per_beat: float = 2.0
    """The slowest beat a recording pass allows for (30 BPM)."""
    save_wait: float = 10.0
    """Looking for the project file a save writes."""
