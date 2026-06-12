"""Topology switching action.

Open or close a line to reroute power around an overloaded corridor. Opening a
line removes a path; closing a previously-open line adds one. Topology changes
are "free" (no fuel cost) but can backfire by overloading a different element or
islanding part of the grid — so every change must be re-solved.

STUB — interface only. No logic implemented yet.
"""

from __future__ import annotations

from pandapower.auxiliary import pandapowerNet


def set_line_state(net: pandapowerNet, line_index: int, in_service: bool) -> None:
    """Open (``in_service=False``) or close (``True``) a single line, in place.

    Parameters
    ----------
    net:
        Sandbox network to mutate.
    line_index:
        Index in ``net.line``.
    in_service:
        Target state for the line.

    TODO
    ----
    * Guard against opening a radial line that would island load buses.
    * Optionally model this with pandapower switches instead of in_service.
    """
    raise NotImplementedError("set_line_state is a stub")


def switchable_lines(net: pandapowerNet) -> list[int]:
    """Return indices of lines that are safe candidates to switch.

    Used to build the fixed action menu the agent chooses from.

    TODO
    ----
    * Filter out lines whose removal trivially islands a bus.
    """
    raise NotImplementedError("switchable_lines is a stub")
