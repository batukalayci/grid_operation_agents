"""Generator redispatch action.

Shift active-power output from one generator to another while keeping total
generation balanced against demand. This reroutes power flows and is the primary
lever for relieving line overloads without shedding any load.

STUB — interface only. No logic implemented yet.
"""

from __future__ import annotations

from pandapower.auxiliary import pandapowerNet


def redispatch(
    net: pandapowerNet,
    gen_up: int,
    gen_down: int,
    delta_mw: float,
) -> None:
    """Increase one generator's output and decrease another's by the same amount.

    Applying equal-and-opposite changes keeps supply == demand, so the power
    flow stays balanced and the slack bus does not have to absorb the shift.

    Parameters
    ----------
    net:
        Sandbox network to mutate in place.
    gen_up:
        Index in ``net.gen`` of the generator to ramp up.
    gen_down:
        Index in ``net.gen`` of the generator to ramp down.
    delta_mw:
        Megawatts to move from ``gen_down`` to ``gen_up`` (must be > 0).

    TODO
    ----
    * Validate ``delta_mw`` against each generator's min/max p_mw limits.
    * Decide handling when ``gen_down`` would go below its minimum (clamp? fail?).
    * Consider whether the slack/ext_grid should ever participate.
    """
    raise NotImplementedError("redispatch is a stub")


def available_redispatch_pairs(net: pandapowerNet) -> list[tuple[int, int]]:
    """Enumerate valid (gen_up, gen_down) generator index pairs.

    Used to build the fixed action menu the agent chooses from.

    TODO
    ----
    * Exclude pairs where one generator has no headroom / no floor.
    """
    raise NotImplementedError("available_redispatch_pairs is a stub")
