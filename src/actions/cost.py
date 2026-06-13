"""Cost model for actions — shared by the agent and the OPF baseline.

The network ships with quadratic generator cost functions in ``net.poly_cost``
(cost = cp0 + cp1*p + cp2*p^2, in EUR, per generator and the ext_grid). We reuse
those exact functions so the agent and the OPF baseline are scored on the same
ruler. Load curtailment is priced separately at a high penalty (value of lost
load) so the agent treats it as a genuine last resort.
"""

from __future__ import annotations

from pandapower.auxiliary import pandapowerNet

# Value of lost load: EUR per MW of demand shed. Set far above any generator's
# marginal cost so curtailment is always the most expensive way to fix the grid.
VOLL_EUR_PER_MW = 1000.0


def dispatch_cost(net: pandapowerNet) -> float:
    """Total generation cost of the *solved* network, from ``net.poly_cost``.

    Requires a power flow to have been run (uses ``res_gen`` / ``res_ext_grid``).
    Returns 0.0 if the network has no cost data.
    """
    if not len(net.poly_cost):
        return 0.0

    total = 0.0
    for _, row in net.poly_cost.iterrows():
        el = int(row["element"])
        et = row["et"]
        if et == "gen":
            p = float(net.res_gen.at[el, "p_mw"])
        elif et == "ext_grid":
            p = float(net.res_ext_grid.at[el, "p_mw"])
        else:
            continue
        total += (
            float(row["cp0_eur"])
            + float(row["cp1_eur_per_mw"]) * p
            + float(row["cp2_eur_per_mw2"]) * p * p
        )
    return total


def curtailment_cost(total_shed_mw: float) -> float:
    """Penalty cost for shedding ``total_shed_mw`` of load."""
    return VOLL_EUR_PER_MW * max(0.0, total_shed_mw)


def solution_cost(net: pandapowerNet, total_shed_mw: float = 0.0) -> float:
    """Full cost of a solved, remediated network: generation + curtailment.

    This is the headline number used to compare the agent against OPF.
    """
    return dispatch_cost(net) + curtailment_cost(total_shed_mw)
