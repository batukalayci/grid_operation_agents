"""Load curtailment action (last resort).

Shed (reduce) load at a bus when no combination of redispatch and topology can
keep the grid within limits. Curtailment always works to relieve overloads but
is the most expensive/costly action socially, so the agent should treat it as a
last resort and minimise the megawatts shed.

STUB — interface only. No logic implemented yet.
"""

from __future__ import annotations

from pandapower.auxiliary import pandapowerNet


def curtail_load(net: pandapowerNet, load_index: int, fraction: float) -> float:
    """Reduce a load's active power by a fraction, in place.

    Parameters
    ----------
    net:
        Sandbox network to mutate.
    load_index:
        Index in ``net.load``.
    fraction:
        Fraction of the load's current ``p_mw`` to shed, in [0, 1].

    Returns
    -------
    float
        Megawatts actually shed (used for cost accounting in metrics).

    TODO
    ----
    * Scale q_mw alongside p_mw to keep a constant power factor.
    * Track cumulative shed MW so the agent/metrics can price it.
    """
    raise NotImplementedError("curtail_load is a stub")


def curtailable_loads(net: pandapowerNet) -> list[int]:
    """Return indices of loads eligible for curtailment.

    TODO
    ----
    * Optionally exclude critical loads that must never be shed.
    """
    raise NotImplementedError("curtailable_loads is a stub")
