"""Demo: real German grid (Oberrhein, MV) on an interactive map.

Run from the gridfans/ directory:
    python demo_real_grid.py

Opens a browser tab with an interactive OpenStreetMap plot.
No API key needed.
"""

import pandapower as pp

from src.grid.real_networks import load_real_network, list_real_networks, REAL_NETWORK_REGISTRY
from src.grid.powerflow import run_powerflow
from src.viz.geo_plot import plot_geo_network

# ── 1. What networks are available? ──────────────────────────────────────────
print("Available real networks:")
for name, meta in list_real_networks().items():
    print(f"  {name}: {meta['description']}")
    print(f"    {meta['n_buses']} buses, {meta['n_sgen']} solar/wind units")
    print(f"    Centre: {meta['lat_center']}°N  {meta['lon_center']}°E")

print()

# ── 2. Load at different solar levels ────────────────────────────────────────
SCENARIOS = [
    ("Healthy grid (today's solar ×1)", 1.0),
    ("Near-future buildout (×4) — E.ON demo overload", 4.0),
]

for title, scale in SCENARIOS:
    print(f"--- {title} ---")
    net = load_real_network("mv_oberrhein", solar_scale=scale)
    result = run_powerflow(net)

    overloaded_lines = [i for i, p in result.line_loading_pct.items() if p > 100]
    trafo_pcts = [f"{p:.1f}%" for p in result.trafo_loading_pct.values()]
    max_line_pct = max(result.line_loading_pct.values(), default=0)

    print(f"  converged      : {result.converged}")
    print(f"  overloaded lines: {len(overloaded_lines)}")
    print(f"  max line loading: {max_line_pct:.1f}%")
    print(f"  trafo loadings : {trafo_pcts}")
    print()

# ── 3. Show the overloaded scenario on an interactive map ────────────────────
print("Opening interactive map in browser — solar ×4 scenario…")

net = load_real_network("mv_oberrhein", solar_scale=4.0)
result = run_powerflow(net)

fig = plot_geo_network(
    net,
    result,
    title="Oberrhein MV grid — 4× solar (E.ON demo scenario)",
    zoom=11,
)

# .show() opens your default browser with the interactive Plotly map.
fig.show()

print("Done. Use the map controls to zoom/pan. Hover over any element for details.")
