"""Network loading and sandboxing for the grid agent.

This module is the single source of truth for *which* network we operate on and
how we make safe, throwaway copies of it. Everything downstream (power flow,
contingency screening, actions, the agent) operates on a pandapower ``net``
object produced here.

Design notes
------------
* We default to the IEEE 14-bus case that ships with pandapower. It is small,
  converges reliably, and is well understood — ideal for a live demo.
* "Sandboxing" means: before we apply a candidate action (redispatch, topology
  change, curtailment) we deep-copy the network, mutate the copy, solve it, and
  throw it away. The canonical network is never mutated by speculative actions.
"""

from __future__ import annotations

import copy

import pandapower as pp
import pandapower.networks as pp_networks
from pandapower.auxiliary import pandapowerNet

# The default study network. IEEE 14-bus: 14 buses, 5 generators (incl. the
# slack / ext_grid), a handful of transformers and lines. Ships with pandapower.
DEFAULT_NETWORK = "case14"

# Supported study grids. All ship with pandapower, carry generator cost data (so
# the OPF baseline works), and were verified to converge intact, stay safe after
# calibration, and produce interesting N-1 contingencies. case57 is deliberately
# excluded: its OPF does not converge. Bigger grids (esp. case118) give a richer
# demo but are heavier — more contingencies to screen and a larger LLM prompt.
SUPPORTED_NETWORKS: dict[str, str] = {
    "case14": "IEEE 14-bus (small, default)",
    "case30": "IEEE 30-bus",
    "case39": "IEEE 39-bus (New England)",
    "case118": "IEEE 118-bus (large)",
}


# Out of the box, pandapower's case14 carries enormous line/trafo ratings, so
# base-case loadings sit near ~1-2% and NO single outage ever causes a thermal
# overload — there would be nothing for the agent to fix. We therefore derive
# realistic thermal limits from the base-case flows plus a security margin: rate
# each branch so it runs at ``TARGET_BASE_LOADING_PCT`` in the intact network.
# An N-1 outage then redistributes flow and pushes some branches past 100%.
TARGET_BASE_LOADING_PCT = 60.0


def load_network(
    name: str = DEFAULT_NETWORK,
    calibrate: bool = True,
    target_base_loading_pct: float = TARGET_BASE_LOADING_PCT,
) -> pandapowerNet:
    """Load a fresh copy of the study network.

    Parameters
    ----------
    name:
        Identifier of the network to load. Currently only ``"case14"`` (the
        IEEE 14-bus system) is supported, but the indirection lets us swap in
        another small textbook case later without touching callers.
    calibrate:
        If True (default), tighten branch thermal ratings so the intact grid
        runs at ``target_base_loading_pct`` — see :func:`calibrate_thermal_limits`.
        Without this the network is too lightly loaded to ever produce N-1
        overloads. Pass False to keep pandapower's native ratings.
    target_base_loading_pct:
        Desired worst-case branch loading in the intact network, in percent.

    Returns
    -------
    pandapowerNet
        A freshly loaded network with all elements in service.
    """
    if name not in SUPPORTED_NETWORKS:
        raise ValueError(
            f"Unknown network {name!r}. Supported: {list(SUPPORTED_NETWORKS)}. "
            "Stick to these verified textbook cases so power flow + OPF converge live."
        )
    net = getattr(pp_networks, name)()

    # Give the network a human-readable name for logging / UI.
    net.name = name

    if calibrate:
        calibrate_thermal_limits(net, target_base_loading_pct)

    return net


def calibrate_thermal_limits(
    net: pandapowerNet,
    target_base_loading_pct: float = TARGET_BASE_LOADING_PCT,
) -> pandapowerNet:
    """Rate transmission lines so the intact grid runs at a chosen loading.

    Solves the base-case power flow once, then sets each line's ``max_i_ka`` so
    its base loading equals ``target_base_loading_pct``. This leaves headroom
    that a single outage can eat into, producing the overloads the agent relieves.

    Transformers are intentionally left at their native ratings: a transformer's
    ``sn_mva`` also defines its impedance (via ``vk_percent``), so rescaling it
    would change the power flow itself rather than just the limit. Line outages
    carry the overload scenarios, which is realistic for this network.
    """
    pp.runpp(net)
    target = target_base_loading_pct / 100.0

    # Line loading% ~ i_ka / max_i_ka, so max_i_ka = i_ka / target hits the target.
    # max_i_ka is a pure rating and does not affect the power flow.
    net.line["max_i_ka"] = (net.res_line.i_ka / target).clip(lower=1e-3)

    return net


def sandbox_copy(net: pandapowerNet) -> pandapowerNet:
    """Return a deep, independent copy of ``net`` for speculative changes.

    The agent proposes an action, we apply it to a sandbox copy, solve, and
    decide whether to keep it. Mutating the copy can never corrupt the
    canonical network.
    """
    return copy.deepcopy(net)


def reset_network(name: str = DEFAULT_NETWORK) -> pandapowerNet:
    """Reload the network from scratch, discarding any modifications.

    Equivalent to :func:`load_network`, named separately to make intent obvious
    at call sites that are recovering from a botched action or restarting a run.
    """
    return load_network(name)


def network_summary(net: pandapowerNet) -> dict:
    """Return a small dict describing the network topology (no power flow).

    Useful for logging and for the agent's initial observation of the system.
    """
    return {
        "name": getattr(net, "name", "unknown"),
        "n_bus": len(net.bus),
        "n_line": len(net.line),
        "n_trafo": len(net.trafo),
        "n_gen": len(net.gen),
        "n_sgen": len(net.sgen),
        "n_load": len(net.load),
        "n_ext_grid": len(net.ext_grid),
        "total_load_mw": float(net.load.p_mw.sum()) if len(net.load) else 0.0,
    }


if __name__ == "__main__":  # pragma: no cover - manual smoke test
    n = load_network()
    print(f"Loaded network: {n.name}")
    for k, v in network_summary(n).items():
        print(f"  {k:>16}: {v}")
