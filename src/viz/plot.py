"""Visualisation helpers for the demo UI.

The dependable visual is a per-branch loading bar chart: each line/transformer as
a bar, coloured green→amber→red by how loaded it is, with a 100% limit line. As
the agent fixes the grid, bars drop back under the red line — a clear "watch the
grid respond" picture that needs no geographic coordinates.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")  # headless backend, safe inside Streamlit
import matplotlib.pyplot as plt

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
