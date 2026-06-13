"""Security-constrained OPF baseline via pandapower (``runopp``).

This is the benchmark the agent is scored against: given the post-contingency
grid, OPF returns the cheapest generator setpoints that keep every line/voltage
within limits — the provable optimum. The agent never sees this; we compute it
separately to measure how close the agent got.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandapower as pp
from pandapower.auxiliary import pandapowerNet

from ..actions.cost import dispatch_cost
from ..grid.contingency import apply_outage
from ..grid.network import sandbox_copy
from ..grid.powerflow import MAX_BUS_VM_PU, MAX_LINE_LOADING_PCT, MIN_BUS_VM_PU


@dataclass
class OPFResult:
    """Outcome of the OPF baseline on one contingency."""

    feasible: bool
    total_cost: float = 0.0
    gen_setpoints_mw: dict[int, float] = field(default_factory=dict)
    load_shed_mw: float = 0.0


def solve_opf(
    net: pandapowerNet,
    element_type: str | None = None,
    index: int | None = None,
    max_loading_pct: float = MAX_LINE_LOADING_PCT,
    min_vm_pu: float = MIN_BUS_VM_PU,
    max_vm_pu: float = MAX_BUS_VM_PU,
) -> OPFResult:
    """Solve security-constrained OPF for the (post-contingency) network.

    The grid ships with quadratic cost functions in ``net.poly_cost``, so we set
    the operating constraints and call ``runopp``. Returns ``feasible=False`` if
    the optimizer cannot find a within-limits dispatch.
    """
    work = sandbox_copy(net)
    if element_type is not None and index is not None:
        apply_outage(work, element_type, index)

    # Operating constraints OPF must respect.
    work.line["max_loading_percent"] = max_loading_pct
    if len(work.trafo):
        work.trafo["max_loading_percent"] = max_loading_pct
    work.bus["min_vm_pu"] = min_vm_pu
    work.bus["max_vm_pu"] = max_vm_pu

    try:
        pp.runopp(work)
    except Exception:
        return OPFResult(feasible=False)

    setpoints = {int(i): float(work.res_gen.at[i, "p_mw"]) for i in work.gen.index}
    return OPFResult(
        feasible=True,
        total_cost=dispatch_cost(work),
        gen_setpoints_mw=setpoints,
        load_shed_mw=0.0,  # this formulation redispatches only; no load shedding
    )


def opf_advice(net: pandapowerNet) -> str:
    """Run OPF on the CURRENT grid and describe its recommendation, in plain text.

    This is the advisory the agent reads when it calls the ``consult_opf`` tool.
    It does NOT change the grid — it solves OPF on a sandbox of the current state
    and reports the cheapest within-limits generator dispatch (or that none
    exists), so the agent can decide whether to follow, adapt, or override it and
    explain why.
    """
    res = solve_opf(net)  # current topology, no new outage applied
    if not res.feasible:
        return (
            "OPF result: INFEASIBLE. There is no generator redispatch alone that "
            "keeps every line and voltage within limits for the current grid. You "
            "will likely need to open/close a line or shed load. (Note: this OPF "
            "formulation can only redispatch generators — it cannot shed load.)"
        )

    lines = [
        "OPF result: FEASIBLE — cheapest within-limits generator dispatch for the "
        "current grid:",
        f"  optimal generation cost: {res.total_cost:.0f} EUR",
        "  recommended generator setpoints (enact with set_generator_output):",
    ]
    for gi, p in sorted(res.gen_setpoints_mw.items()):
        cur = float(net.gen.at[gi, "p_mw"])
        lines.append(f"    gen {gi}: {cur:.0f} MW -> {p:.0f} MW  ({p - cur:+.0f} MW)")
    lines.append(
        "This is ADVISORY. Apply it, adapt it, or override it — and state in your "
        "reasoning why you did. The power-flow solver still validates each action you take."
    )
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover - manual smoke test
    from ..grid.network import load_network

    net = load_network()
    res = solve_opf(net, "line", 0)
    print(f"feasible={res.feasible}  optimal cost={res.total_cost:.0f} EUR")
    print("setpoints:", {k: round(v, 1) for k, v in res.gen_setpoints_mw.items()})
