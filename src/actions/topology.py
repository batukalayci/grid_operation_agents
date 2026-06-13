"""Topology switching action.

Open or close a line to reroute power around an overloaded corridor. Switching is
"free" (no fuel cost) but can backfire — opening a line may overload a different
one or island part of the grid — so every change must be re-solved and checked.
"""

from __future__ import annotations

from pandapower.auxiliary import pandapowerNet

from ..grid.network import sandbox_copy
from ..grid.powerflow import run_powerflow


def set_line_state(net: pandapowerNet, line_index: int, in_service: bool) -> None:
    """Open (``in_service=False``) or close (``True``) a single line, in place."""
    net.line.at[line_index, "in_service"] = bool(in_service)


def switchable_lines(net: pandapowerNet, test_islanding: bool = True) -> list[int]:
    """Return indices of in-service lines that can be opened without islanding.

    Each candidate is opened on a sandbox copy and the power flow is run; lines
    whose removal makes the grid fail to converge (i.e. island a bus / lose
    supply) are excluded. With ``test_islanding=False`` this check is skipped and
    all in-service lines are returned (cheaper, but the agent may pick a line
    that islands and get a non-convergence back).
    """
    candidates = [int(i) for i in net.line.index if net.line.at[i, "in_service"]]
    if not test_islanding:
        return candidates

    safe: list[int] = []
    for idx in candidates:
        sandbox = sandbox_copy(net)
        set_line_state(sandbox, idx, False)
        if run_powerflow(sandbox).converged:
            safe.append(idx)
    return safe
