"""Grid plotting: draw the network, colour lines by loading %.

Used by the Streamlit app to show, at a glance, where the grid is stressed:
green = lightly loaded, red = at/over its thermal limit. Bus markers can be
shaded by voltage.

STUB — interface only. No logic implemented yet.
"""

from __future__ import annotations

from typing import Any

from pandapower.auxiliary import pandapowerNet

from ..grid.powerflow import PFResult


def plot_network(
    net: pandapowerNet,
    result: PFResult | None = None,
    title: str = "",
) -> Any:
    """Render the network coloured by line loading and bus voltage.

    Parameters
    ----------
    net:
        Network to draw (uses bus geodata if present, else a generated layout).
    result:
        Optional solved :class:`PFResult`; when given, lines are coloured by
        loading % and overloaded lines highlighted.
    title:
        Plot title.

    Returns
    -------
    matplotlib Figure (or pandapower/plotly figure) for embedding in Streamlit.

    TODO
    ----
    * Use pandapower.plotting (simple_plot / create_*_collection) for case14,
      which has bus geodata.
    * Build a green->red colormap keyed on loading_percent; mark > 100% bold.
    """
    raise NotImplementedError("plot_network is a stub")
