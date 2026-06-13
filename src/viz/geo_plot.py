"""Interactive geographic map plots for real-coordinate distribution grids.

Uses Plotly with OpenStreetMap tiles (no API key required). Returns a
``plotly.graph_objects.Figure`` that Streamlit renders with
``st.plotly_chart(fig, use_container_width=True)``.

Primary use: visualise mv_oberrhein (or any pandapower network whose
``net.bus`` has a ``geo`` column with GeoJSON Point strings) coloured
by branch loading from a power-flow result.
"""

from __future__ import annotations

import json
from typing import Optional

import plotly.graph_objects as go
from pandapower.auxiliary import pandapowerNet

from ..grid.powerflow import PFResult

_GREEN = "#2ca02c"
_AMBER = "#ff7f0e"
_RED = "#d62728"
_GREY = "#aaaaaa"


def _loading_colour(pct: float, limit: float = 100.0) -> str:
    if pct > limit:
        return _RED
    if pct > 0.8 * limit:
        return _AMBER
    return _GREEN


def _bus_latlon(net: pandapowerNet) -> dict[int, tuple[float, float]]:
    """Extract {bus_index: (lat, lon)} from net.bus['geo'] GeoJSON column.

    mv_oberrhein stores geometry as GeoJSON Point strings:
    {"type": "Point", "coordinates": [lon, lat]}   ← note lon-first (GeoJSON spec)
    """
    pos: dict[int, tuple[float, float]] = {}
    if "geo" not in net.bus.columns:
        return pos
    for idx in net.bus.index:
        g = net.bus.at[idx, "geo"]
        if g is None or (isinstance(g, float)):
            continue
        if isinstance(g, str):
            g = json.loads(g)
        lon, lat = g["coordinates"]  # GeoJSON is always [lon, lat]
        pos[int(idx)] = (float(lat), float(lon))
    return pos


def plot_geo_network(
    net: pandapowerNet,
    result: Optional[PFResult] = None,
    title: str = "",
    max_loading: float = 100.0,
    zoom: int = 11,
) -> go.Figure:
    """Interactive OpenStreetMap plot of a real-coordinate grid coloured by loading.

    Parameters
    ----------
    net:
        pandapowerNet with real GPS coordinates in ``net.bus['geo']``.
    result:
        Power-flow result for colouring. If None, all branches are grey
        (topology-only view, no power flow needed).
    title:
        Plot title shown above the map.
    max_loading:
        Threshold (%) above which a branch is overloaded (drawn bold red).
    zoom:
        Initial OSM zoom level. 11 fits the Oberrhein network comfortably.

    Returns
    -------
    plotly.graph_objects.Figure
    """
    pos = _bus_latlon(net)
    if not pos:
        fig = go.Figure()
        fig.add_annotation(text="No GPS geodata found in net.bus['geo']", showarrow=False)
        return fig

    lat_center = sum(v[0] for v in pos.values()) / len(pos)
    lon_center = sum(v[1] for v in pos.values()) / len(pos)

    traces: list[go.BaseTraceType] = []

    # -- Transmission lines ---------------------------------------------------
    for i in net.line.index:
        fb = int(net.line.at[i, "from_bus"])
        tb = int(net.line.at[i, "to_bus"])
        if fb not in pos or tb not in pos:
            continue
        lat_a, lon_a = pos[fb]
        lat_b, lon_b = pos[tb]

        in_service = bool(net.line.at[i, "in_service"])
        if not in_service:
            colour, width = _GREY, 1.5
            hover = f"Line {i} — out of service"
        elif result is not None and result.converged:
            pct = result.line_loading_pct.get(int(i), 0.0)
            colour = _loading_colour(pct, max_loading)
            width = 4.0 if pct > max_loading else 2.0
            hover = f"Line {i}: {pct:.1f}%"
        else:
            colour, width = _GREY, 1.5
            hover = f"Line {i}"

        traces.append(go.Scattermapbox(
            lat=[lat_a, lat_b, None],
            lon=[lon_a, lon_b, None],
            mode="lines",
            line=dict(color=colour, width=width),
            hovertemplate=hover + "<extra></extra>",
            showlegend=False,
        ))

    # -- Transformers ----------------------------------------------------------
    for i in net.trafo.index:
        hb = int(net.trafo.at[i, "hv_bus"])
        lb = int(net.trafo.at[i, "lv_bus"])
        if hb not in pos or lb not in pos:
            continue
        lat_a, lon_a = pos[hb]
        lat_b, lon_b = pos[lb]
        if result is not None and result.converged:
            pct = result.trafo_loading_pct.get(int(i), 0.0)
            colour = _loading_colour(pct, max_loading)
            width = 4.5 if pct > max_loading else 3.0
            hover = f"Trafo {i}: {pct:.1f}%"
        else:
            colour, width = "#555555", 3.0
            hover = f"Trafo {i}"
        traces.append(go.Scattermapbox(
            lat=[lat_a, lat_b, None],
            lon=[lon_a, lon_b, None],
            mode="lines",
            line=dict(color=colour, width=width),
            hovertemplate=hover + "<extra></extra>",
            showlegend=False,
        ))

    # -- Buses (coloured red if voltage out of band) ---------------------------
    bus_lat, bus_lon, bus_colour, bus_text = [], [], [], []
    for b, (lat, lon) in pos.items():
        vm = result.bus_vm_pu.get(b) if (result and result.converged) else None
        bad = vm is not None and (vm < 0.9 or vm > 1.1)
        bus_lat.append(lat)
        bus_lon.append(lon)
        bus_colour.append("crimson" if bad else "#34568b")
        bus_text.append(f"Bus {b}" + (f"<br>V = {vm:.3f} pu" if vm is not None else ""))

    traces.append(go.Scattermapbox(
        lat=bus_lat, lon=bus_lon,
        mode="markers",
        marker=dict(size=6, color=bus_colour),
        text=bus_text,
        hovertemplate="%{text}<extra></extra>",
        name="Buses",
        showlegend=True,
    ))

    # -- Solar / wind generators (sgen) ----------------------------------------
    if len(net.sgen):
        sg_lat, sg_lon, sg_text = [], [], []
        for i in net.sgen.index:
            b = int(net.sgen.at[i, "bus"])
            if b not in pos:
                continue
            lat, lon = pos[b]
            sg_lat.append(lat)
            sg_lon.append(lon)
            sg_text.append(
                f"PV/Wind — bus {b}<br>{net.sgen.at[i, 'p_mw']:.2f} MW"
            )
        if sg_lat:
            traces.append(go.Scattermapbox(
                lat=sg_lat, lon=sg_lon,
                mode="markers",
                marker=dict(size=9, color="gold", symbol="star"),
                text=sg_text,
                hovertemplate="%{text}<extra></extra>",
                name="Solar / Wind",
                showlegend=True,
            ))

    # -- HV/MV substations (ext_grid buses) ------------------------------------
    if len(net.ext_grid):
        sub_lat, sub_lon, sub_text = [], [], []
        for i in net.ext_grid.index:
            b = int(net.ext_grid.at[i, "bus"])
            if b not in pos:
                continue
            lat, lon = pos[b]
            sub_lat.append(lat)
            sub_lon.append(lon)
            sub_text.append(f"Substation — bus {b}")
        if sub_lat:
            traces.append(go.Scattermapbox(
                lat=sub_lat, lon=sub_lon,
                mode="markers",
                marker=dict(size=14, color="black", symbol="square"),
                text=sub_text,
                hovertemplate="%{text}<extra></extra>",
                name="Substation (HV/MV)",
                showlegend=True,
            ))

    layout = go.Layout(
        title=dict(text=title or getattr(net, "name", ""), font=dict(size=14)),
        mapbox=dict(
            style="open-street-map",
            center=dict(lat=lat_center, lon=lon_center),
            zoom=zoom,
        ),
        margin=dict(l=0, r=0, t=40, b=0),
        height=560,
        legend=dict(
            x=0.01, y=0.99,
            bgcolor="rgba(255,255,255,0.85)",
            bordercolor="#cccccc",
            borderwidth=1,
        ),
    )

    return go.Figure(data=traces, layout=layout)
