"""Inverter-based reactive power / voltage regulation action.

Solar PV inverters can inject or absorb reactive power (VAR) without changing
their active power output. Adjusting Q shifts the voltage profile at nearby
buses, which can pull an overvoltage down or push an undervoltage up. This is
the cheapest voltage correction available — no fuel cost, no load shed.

The action operates on sgen elements that were created with controllable=True
(added by network.add_solar_inverters).
"""

from __future__ import annotations

from pandapower.auxiliary import pandapowerNet


def set_inverter_var(
    net: pandapowerNet,
    sgen_index: int,
    q_mvar: float,
) -> float:
    """Set the reactive power output of a solar inverter, in place.

    Parameters
    ----------
    net:
        Sandbox network to mutate.
    sgen_index:
        Index in ``net.sgen`` of the target inverter.
    q_mvar:
        Desired reactive power in MVAR.
        Positive = inject (raises nearby voltage).
        Negative = absorb (lowers nearby voltage).
        Clamped to the inverter's [min_q_mvar, max_q_mvar] rating.

    Returns
    -------
    float
        The actual q_mvar applied after clamping.
    """
    max_q = float(net.sgen.at[sgen_index, "max_q_mvar"])
    min_q = float(net.sgen.at[sgen_index, "min_q_mvar"])
    q_clamped = float(max(min_q, min(max_q, q_mvar)))
    net.sgen.at[sgen_index, "q_mvar"] = q_clamped
    return q_clamped


def available_inverters(net: pandapowerNet) -> list[int]:
    """Return indices of controllable solar inverters in ``net.sgen``.

    Only sgen elements with controllable=True (added by add_solar_inverters)
    are returned. Used to build the fixed action menu for the agent.
    """
    if net.sgen.empty:
        return []
    mask = net.sgen.get("controllable", False).astype(bool)
    return list(net.sgen[mask].index)
