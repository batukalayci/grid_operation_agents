"""Visualisation helpers for the demo UI.

The dependable visual is a per-branch loading bar chart: each line/transformer as
a bar, coloured green→amber→red by how loaded it is, with a 100% limit line. As
the agent fixes the grid, bars drop back under the red line — a clear "watch the
grid respond" picture that needs no geographic coordinates.
"""

from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")  # headless backend, safe inside Streamlit
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from pandapower.auxiliary import pandapowerNet

from ..grid.powerflow import PFResult

# Colour thresholds on loading %.
_GREEN = "#2ca02c"
_AMBER = "#ff7f0e"
_RED = "#d62728"


def _colour(loading_pct: float, limit: float) -> str:
    if loading_pct > limit:
        return _RED
    if loading_pct > 0.8 * limit:
        return _AMBER
    return _GREEN


def plot_loadings(result: PFResult, title: str = "", max_loading: float = 100.0):
    """Bar chart of every branch's loading %, coloured by stress level.

    Returns a matplotlib Figure for ``st.pyplot``. If the network didn't
    converge, returns a small figure stating that instead.
    """
    fig, ax = plt.subplots(figsize=(7, 4))

    if not result.converged:
        ax.text(0.5, 0.5, "Power flow did not converge\n(grid split / lost supply)",
                ha="center", va="center", fontsize=12, color=_RED)
        ax.axis("off")
        if title:
            ax.set_title(title)
        return fig

    labels: list[str] = []
    values: list[float] = []
    colours: list[str] = []
    for idx, pct in sorted(result.line_loading_pct.items()):
        labels.append(f"L{idx}")
        values.append(pct)
        colours.append(_colour(pct, max_loading))
    for idx, pct in sorted(result.trafo_loading_pct.items()):
        labels.append(f"T{idx}")
        values.append(pct)
        colours.append(_colour(pct, max_loading))

    ax.bar(labels, values, color=colours)
    ax.axhline(max_loading, color=_RED, linestyle="--", linewidth=1, label=f"{max_loading:.0f}% limit")
    ax.set_ylabel("loading %")
    ax.set_ylim(0, max(120, max(values, default=0) * 1.1))
    ax.set_xlabel("lines (L) and transformers (T)")
    ax.tick_params(axis="x", labelrotation=90, labelsize=7)
    ax.legend(loc="upper right", fontsize=8)
    if title:
        ax.set_title(title)
    fig.tight_layout()
    return fig


def _bus_positions(net: pandapowerNet) -> dict[int, tuple[float, float]]:
    """Bus (x, y) coordinates from the network's geodata, with a layout fallback."""
    pos: dict[int, tuple[float, float]] = {}
    if "geo" in net.bus.columns:
        for idx in net.bus.index:
            g = net.bus.at[idx, "geo"]
            if g is None or (isinstance(g, float)):  # missing / NaN
                continue
            if isinstance(g, str):
                g = json.loads(g)
            x, y = g["coordinates"]
            pos[int(idx)] = (float(x), float(y))

    if not pos:  # no geodata — generate a deterministic layout
        import networkx as nx

        graph = nx.Graph()
        for i in net.line.index:
            graph.add_edge(int(net.line.at[i, "from_bus"]), int(net.line.at[i, "to_bus"]))
        for i in net.trafo.index:
            graph.add_edge(int(net.trafo.at[i, "hv_bus"]), int(net.trafo.at[i, "lv_bus"]))
        pos = {int(k): (float(v[0]), float(v[1])) for k, v in nx.spring_layout(graph, seed=7).items()}
    return pos


def plot_network(net: pandapowerNet, result: PFResult, title: str = "", max_loading: float = 100.0):
    """Draw the grid as a node-link diagram, lines coloured by loading %.

    Buses are dots (red if their voltage is out of band), lines and transformers
    are edges coloured green→amber→red by loading; overloaded branches are drawn
    bold and labelled. Out-of-service branches (the failed element, or a line the
    agent opened) are dashed grey. Returns a matplotlib Figure for ``st.pyplot``.
    """
    fig, ax = plt.subplots(figsize=(6.5, 5.5))
    ax.axis("off")
    if title:
        ax.set_title(title)

    pos = _bus_positions(net)

    def _draw_branch(idx: int, a: int, b: int, in_service: bool, loading: float | None, is_trafo: bool):
        if a not in pos or b not in pos:
            return
        (x1, y1), (x2, y2) = pos[a], pos[b]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        name = ("T" if is_trafo else "L") + str(idx)  # T# = transformer, L# = line
        if not in_service or loading is None:
            ax.plot([x1, x2], [y1, y2], color="lightgray", ls="--", lw=1.2, zorder=1)
            ax.text(mx, my, name, fontsize=6, color="#9a9a9a", ha="center", va="center", zorder=4,
                    bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.6))
            return
        colour = _colour(loading, max_loading)
        overloaded = loading > max_loading
        ax.plot([x1, x2], [y1, y2], color=colour,
                ls=":" if is_trafo else "-",
                lw=3.4 if overloaded else 1.8, zorder=2)
        if loading > 0.8 * max_loading:
            label, lc, fw, fs = f"{name}  {loading:.0f}%", colour, ("bold" if overloaded else "normal"), 7
        else:
            label, lc, fw, fs = name, "#555555", "normal", 6
        ax.text(mx, my, label, fontsize=fs, color=lc, fontweight=fw,
                ha="center", va="center", zorder=4,
                bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.7))

    for i in net.line.index:
        _draw_branch(int(i), int(net.line.at[i, "from_bus"]), int(net.line.at[i, "to_bus"]),
                     bool(net.line.at[i, "in_service"]),
                     result.line_loading_pct.get(int(i)) if result.converged else None, False)
    for i in net.trafo.index:
        _draw_branch(int(i), int(net.trafo.at[i, "hv_bus"]), int(net.trafo.at[i, "lv_bus"]),
                     bool(net.trafo.at[i, "in_service"]),
                     result.trafo_loading_pct.get(int(i)) if result.converged else None, True)

    # Buses — red if voltage out of band.
    for b, (x, y) in pos.items():
        vm = result.bus_vm_pu.get(b) if result.converged else None
        bad = vm is not None and (vm < 0.9 or vm > 1.1)
        ax.scatter([x], [y], s=170, color="crimson" if bad else "#34568b",
                   edgecolors="white", linewidths=1.2, zorder=3)
        ax.annotate(str(b), (x, y), fontsize=7, color="white",
                    ha="center", va="center", zorder=4)

    legend = [
        Line2D([0], [0], color=_GREEN, lw=2, label="≤80% loaded"),
        Line2D([0], [0], color=_AMBER, lw=2, label="80–100%"),
        Line2D([0], [0], color=_RED, lw=3, label=">100% (overload)"),
        Line2D([0], [0], color="#555555", lw=1.8, ls="-", label="L# = line"),
        Line2D([0], [0], color="#555555", lw=1.8, ls=":", label="T# = transformer"),
        Line2D([0], [0], color="lightgray", lw=1.2, ls="--", label="out of service"),
        Line2D([0], [0], color="#34568b", lw=0, marker="o", label="bus (red = bad voltage)"),
    ]
    # Legend below the diagram so it never overlaps the network.
    ax.legend(handles=legend, loc="upper center", bbox_to_anchor=(0.5, -0.01),
              ncol=3, fontsize=7, frameon=False, handlelength=1.6, columnspacing=1.4)
    if not result.converged:
        ax.text(0.5, 0.5, "power flow did not converge (grid split)",
                transform=ax.transAxes, ha="center", color=_RED, fontsize=11)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.94, bottom=0.17)
    return fig

