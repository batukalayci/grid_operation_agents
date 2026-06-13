"""Real German distribution grid networks from pandapower's built-in library.

These networks carry real GPS coordinates and are used for geographic
visualisation and realistic scenario demos — separate from the synthetic
IEEE case networks the main agent loop operates on.

Available networks
------------------
"mv_oberrhein"
    Real MV distribution grid, Oberrhein region (near Offenburg, Germany).
    179 buses, 153 solar/wind sgen, real GPS coordinates.
    The interesting scenario: a sunny midday where rooftop PV floods the
    grid with reverse flow — an authentic DSO overload problem.

Usage
-----
    from src.grid.real_networks import load_real_network
    net = load_real_network("mv_oberrhein", solar_scale=4.0)
    pp.runpp(net)   # then hand to plot_geo_network for the interactive map
"""

from __future__ import annotations

import pandapower as pp
import pandapower.networks as pp_networks
from pandapower.auxiliary import pandapowerNet


# Registry — add entries here as new real networks are onboarded.
REAL_NETWORK_REGISTRY: dict[str, dict] = {
    "mv_oberrhein": {
        "description": "MV distribution grid — Oberrhein region, Germany (~Offenburg)",
        "region": "Oberrhein, Germany",
        "voltage_kv": 20,
        "n_buses": 179,
        "n_sgen": 153,
        "lat_center": 48.41,
        "lon_center": 7.76,
        "has_geodata": True,
        "problem": "reverse-flow solar overload on sunny days",
        "solar_scale_overload": 4.0,  # scale at which 18 lines overload, trafo at 139%
    },
}


def load_real_network(name: str, solar_scale: float = 1.0) -> pandapowerNet:
    """Load a real German distribution network by name.

    Parameters
    ----------
    name:
        Key from ``REAL_NETWORK_REGISTRY``. Currently: ``"mv_oberrhein"``.
    solar_scale:
        Multiply all sgen p_mw by this factor.
        - 1.0 → today's installed capacity, grid healthy.
        - 4.0 → ~4× buildout, 18 lines overloaded, trafo at 139% (demo scenario).

    Returns
    -------
    pandapowerNet ready for ``pp.runpp()``.
    """
    if name == "mv_oberrhein":
        return _load_mv_oberrhein(solar_scale=solar_scale)
    raise ValueError(
        f"Unknown real network {name!r}. Available: {list(REAL_NETWORK_REGISTRY)}"
    )


def list_real_networks() -> dict[str, dict]:
    """Return the registry of available real networks and their metadata."""
    return dict(REAL_NETWORK_REGISTRY)


def _load_mv_oberrhein(solar_scale: float = 1.0) -> pandapowerNet:
    """Load the Oberrhein MV network with solar generation active.

    Always loads scenario='generation' so solar units have real feed-in values.
    At solar_scale=1.0 the grid is healthy (~58% line loading, trafo ~85%).
    At solar_scale=4.0: 18 overloaded lines, trafo at 139%.
    """
    net = pp_networks.mv_oberrhein(scenario="generation")
    net.name = "mv_oberrhein"
    if solar_scale != 1.0 and len(net.sgen):
        net.sgen["p_mw"] = net.sgen["p_mw"] * solar_scale
    return net
