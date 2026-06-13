"""Load curtailment action (last resort).

Shed (reduce) load at a bus when no combination of redispatch and switching keeps
the grid within limits. Curtailment always relieves overloads but cuts customer
demand, so it carries a heavy cost penalty (see ``actions.cost.VOLL_EUR_PER_MW``)
and the agent should minimise the MW shed.
"""

from __future__ import annotations

from pandapower.auxiliary import pandapowerNet


def curtail_load(net: pandapowerNet, load_index: int, fraction: float) -> float:
    """Reduce a load's active (and reactive) power by ``fraction``, in place.

    Parameters
    ----------
    net:
        Sandbox network to mutate.
    load_index:
        Index in ``net.load``.
    fraction:
        Fraction of the load's *current* power to shed, in [0, 1]. Reactive power
        is scaled by the same factor to keep a constant power factor.

    Returns
    -------
    float
        Megawatts actually shed (for cost accounting).
    """
    fraction = min(max(fraction, 0.0), 1.0)
    p_now = float(net.load.at[load_index, "p_mw"])
    shed_mw = p_now * fraction
    net.load.at[load_index, "p_mw"] = p_now - shed_mw
    net.load.at[load_index, "q_mvar"] = float(net.load.at[load_index, "q_mvar"]) * (1.0 - fraction)
    return shed_mw


def curtailable_loads(net: pandapowerNet) -> list[int]:
    """Return indices of in-service loads with non-zero demand to shed."""
    return [
        int(i)
        for i in net.load.index
        if net.load.at[i, "in_service"] and float(net.load.at[i, "p_mw"]) > 0
    ]


def curtail_sgen(net: pandapowerNet, sgen_index: int, fraction: float) -> float:
    """Reduce a solar/wind unit's active feed-in by ``fraction``, in place.

    Parameters
    ----------
    net:
        Sandbox network to mutate.
    sgen_index:
        Index in ``net.sgen``.
    fraction:
        Fraction of the unit's *current* p_mw to curtail, in [0, 1].
        Reactive power is scaled by the same factor.

    Returns
    -------
    float
        Megawatts actually curtailed (for cost/reporting).
    """
    fraction = min(max(fraction, 0.0), 1.0)
    p_now = float(net.sgen.at[sgen_index, "p_mw"])
    curtailed_mw = p_now * fraction
    net.sgen.at[sgen_index, "p_mw"] = p_now - curtailed_mw
    net.sgen.at[sgen_index, "q_mvar"] = float(net.sgen.at[sgen_index, "q_mvar"]) * (1.0 - fraction)
    return curtailed_mw


def curtailable_sgens(net: pandapowerNet, min_mw: float = 0.01) -> list[int]:
    """Return indices of in-service sgen with feed-in above ``min_mw``."""
    return [
        int(i)
        for i in net.sgen.index
        if net.sgen.at[i, "in_service"] and float(net.sgen.at[i, "p_mw"]) > min_mw
    ]
