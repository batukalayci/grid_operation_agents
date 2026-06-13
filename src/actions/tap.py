"""Transformer tap-changing action.

A tap changer adjusts a transformer's turns ratio in discrete steps, which shifts
the voltage on one side (and the reactive-power flow through it). It is mainly a
*voltage* lever — useful for pulling a bus back inside its voltage band — and a
secondary tool for nudging flows. It does not move much active power, so it
rarely fixes a pure thermal overload on its own.

Only transformers that actually have a tap changer are offered. IEEE 14-bus has
three (the other two are fixed-ratio).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from pandapower.auxiliary import pandapowerNet

# When a transformer's tap_min/tap_max aren't specified in the data, allow this
# many discrete steps either side of the neutral position. Kept small so the
# voltage change per move stays physically sensible.
DEFAULT_TAP_RANGE = 2


@dataclass
class TapInfo:
    """A tap-changing transformer's current position and allowed range."""

    trafo_idx: int
    hv_bus: int
    lv_bus: int
    tap_pos: int
    tap_min: int
    tap_max: int
    tap_step_percent: float


def _has_tap_changer(net: pandapowerNet, idx: int) -> bool:
    """True if transformer ``idx`` has an adjustable tap (a defined tap_pos)."""
    return not pd.isna(net.trafo.at[idx, "tap_pos"])


def _tap_bounds(net: pandapowerNet, idx: int) -> tuple[int, int]:
    neutral = net.trafo.at[idx, "tap_neutral"]
    neutral = 0 if pd.isna(neutral) else int(neutral)
    tmin = net.trafo.at[idx, "tap_min"]
    tmax = net.trafo.at[idx, "tap_max"]
    lo = int(tmin) if not pd.isna(tmin) else neutral - DEFAULT_TAP_RANGE
    hi = int(tmax) if not pd.isna(tmax) else neutral + DEFAULT_TAP_RANGE
    return lo, hi


def transformer_taps(net: pandapowerNet) -> list[TapInfo]:
    """List every in-service transformer that has an adjustable tap changer."""
    out: list[TapInfo] = []
    for idx in net.trafo.index:
        if not net.trafo.at[idx, "in_service"] or not _has_tap_changer(net, idx):
            continue
        lo, hi = _tap_bounds(net, idx)
        out.append(
            TapInfo(
                trafo_idx=int(idx),
                hv_bus=int(net.trafo.at[idx, "hv_bus"]),
                lv_bus=int(net.trafo.at[idx, "lv_bus"]),
                tap_pos=int(net.trafo.at[idx, "tap_pos"]),
                tap_min=lo,
                tap_max=hi,
                tap_step_percent=float(net.trafo.at[idx, "tap_step_percent"]),
            )
        )
    return out


def set_transformer_tap(net: pandapowerNet, trafo_idx: int, tap_pos: int) -> int:
    """Set a transformer's tap position (clamped to its range), in place.

    Returns the tap position actually applied after clamping.
    """
    lo, hi = _tap_bounds(net, trafo_idx)
    target = int(min(max(tap_pos, lo), hi))
    net.trafo.at[trafo_idx, "tap_pos"] = target
    return target
