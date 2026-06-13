"""Generator redispatch action.

Change generator active-power setpoints to reroute flow and relieve overloads.
The slack bus (ext_grid) automatically absorbs any supply/demand mismatch when
the power flow re-solves, so changing a single generator's output is a valid,
balanced action: ramping an idle generator *up* pulls power off the slack and
the lines feeding it.

This is the primary, cheapest lever (no load is lost). Every change is clamped
to the generator's [min_p_mw, max_p_mw] limits.
"""

from __future__ import annotations

from dataclasses import dataclass

from pandapower.auxiliary import pandapowerNet


@dataclass
class GenHeadroom:
    """How much a generator can move from its current setpoint."""

    gen_idx: int
    bus: int
    p_mw: float
    min_p_mw: float
    max_p_mw: float

    @property
    def up_mw(self) -> float:
        """MW of additional output available (ramp-up headroom)."""
        return max(0.0, self.max_p_mw - self.p_mw)

    @property
    def down_mw(self) -> float:
        """MW the generator can be backed off (ramp-down headroom)."""
        return max(0.0, self.p_mw - self.min_p_mw)


def generator_headroom(net: pandapowerNet) -> list[GenHeadroom]:
    """List every in-service generator with its current setpoint and headroom.

    Used to build the action menu the agent chooses from, and to validate that a
    proposed redispatch is within limits.
    """
    out: list[GenHeadroom] = []
    for idx in net.gen.index:
        if not net.gen.at[idx, "in_service"]:
            continue
        out.append(
            GenHeadroom(
                gen_idx=int(idx),
                bus=int(net.gen.at[idx, "bus"]),
                p_mw=float(net.gen.at[idx, "p_mw"]),
                min_p_mw=float(net.gen.at[idx, "min_p_mw"]),
                max_p_mw=float(net.gen.at[idx, "max_p_mw"]),
            )
        )
    return out


def set_gen_p(net: pandapowerNet, gen_idx: int, p_mw: float) -> float:
    """Set one generator's active-power output (clamped to its limits), in place.

    The slack/ext_grid rebalances the difference when the flow re-solves, so this
    is the core, self-balancing redispatch primitive.

    Returns
    -------
    float
        The setpoint actually applied after clamping.
    """
    lo = float(net.gen.at[gen_idx, "min_p_mw"])
    hi = float(net.gen.at[gen_idx, "max_p_mw"])
    target = min(max(p_mw, lo), hi)
    net.gen.at[gen_idx, "p_mw"] = target
    return target


def redispatch(net: pandapowerNet, gen_up: int, gen_down: int, delta_mw: float) -> None:
    """Move ``delta_mw`` of output from ``gen_down`` to ``gen_up``, in place.

    Equal-and-opposite changes keep total generation constant (supply == demand)
    without leaning on the slack. Both ends are clamped to their limits, so the
    realized shift may be smaller than ``delta_mw`` if a limit binds.
    """
    if delta_mw <= 0:
        raise ValueError("delta_mw must be > 0")
    up_now = float(net.gen.at[gen_up, "p_mw"])
    down_now = float(net.gen.at[gen_down, "p_mw"])
    set_gen_p(net, gen_up, up_now + delta_mw)
    set_gen_p(net, gen_down, down_now - delta_mw)


def available_redispatch_pairs(net: pandapowerNet) -> list[tuple[int, int]]:
    """Enumerate (gen_up, gen_down) pairs where both ends have headroom."""
    head = generator_headroom(net)
    ups = [g.gen_idx for g in head if g.up_mw > 0]
    downs = [g.gen_idx for g in head if g.down_mw > 0]
    return [(u, d) for u in ups for d in downs if u != d]
