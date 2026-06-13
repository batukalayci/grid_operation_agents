"""Scale the IEEE 14-bus network to real German grid conditions from SMARD.de.

Uses two CSVs exported from smard.de:
  consumption.csv  — hourly grid load → scales all network loads
  generation.csv   — hourly generation mix → solar column scales sgen outputs

The IEEE 14-bus topology, line impedances, and thermal limits are unchanged.
SMARD only sets the operating point (how hard the grid is pushed at a given hour).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from pandapower.auxiliary import pandapowerNet

from .network import sandbox_copy

_LOAD_COL = "grid load [MWh] Calculated resolutions"
_SOLAR_COL = "Photovoltaics [MWh] Calculated resolutions"


def load_smard_data(
    consumption_path: str | Path = "consumption.csv",
    generation_path: str | Path = "generation.csv",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Parse both SMARD CSVs and return DataFrames indexed by timestamp."""
    return _parse_csv(consumption_path), _parse_csv(generation_path)


def _parse_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(str(path), sep=";", thousands=",", na_values=["-", "–", "—"])
    df["timestamp"] = pd.to_datetime(df["Start date"])
    return df.set_index("timestamp").sort_index()


def available_timestamps(consumption_df: pd.DataFrame) -> list[pd.Timestamp]:
    return sorted(consumption_df.index.tolist())


def apply_smard_scenario(
    net: pandapowerNet,
    timestamp: pd.Timestamp,
    consumption_df: pd.DataFrame,
    generation_df: pd.DataFrame,
) -> tuple[pandapowerNet, float]:
    """Return a sandbox copy of net scaled to the given SMARD hour.

    All loads are multiplied by ``hour_load / mean_load``.
    Solar inverters (sgen) are scaled by ``hour_solar / mean_solar``.

    Returns
    -------
    (scaled_net, load_scale)
        load_scale > 1 means peak demand, < 1 means off-peak.
    """
    work = sandbox_copy(net)

    # --- Load scaling ---
    load_series = pd.to_numeric(consumption_df[_LOAD_COL], errors="coerce").dropna()
    mean_load = float(load_series.mean())
    hour_load = float(pd.to_numeric(consumption_df.loc[timestamp, _LOAD_COL], errors="coerce"))
    load_scale = hour_load / mean_load

    work.load["p_mw"] = net.load["p_mw"] * load_scale
    work.load["q_mvar"] = net.load["q_mvar"] * load_scale

    # --- Solar scaling (sgen) ---
    if _SOLAR_COL in generation_df.columns and len(work.sgen) > 0:
        solar_series = pd.to_numeric(generation_df[_SOLAR_COL], errors="coerce").dropna()
        mean_solar = float(solar_series.mean())
        if mean_solar > 0:
            hour_solar = pd.to_numeric(generation_df.loc[timestamp, _SOLAR_COL], errors="coerce")
            if pd.notna(hour_solar):
                solar_scale = max(0.0, float(hour_solar) / mean_solar)
                work.sgen["p_mw"] = net.sgen["p_mw"] * solar_scale

    return work, load_scale
