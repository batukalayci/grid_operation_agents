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


def load_network(name: str = DEFAULT_NETWORK) -> pandapowerNet:
    """Load a fresh copy of the study network.

    Parameters
    ----------
    name:
        Identifier of the network to load. Currently only ``"case14"`` (the
        IEEE 14-bus system) is supported, but the indirection lets us swap in
        another small textbook case later without touching callers.

    Returns
    -------
    pandapowerNet
        A freshly loaded network with all elements in service.
    """
    if name == "case14":
        net = pp_networks.case14()
    else:
        raise ValueError(
            f"Unknown network {name!r}. Supported: 'case14'. "
            "Stick to small textbook cases so power flow converges live."
        )

    # Give the network a human-readable name for logging / UI.
    net.name = name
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
