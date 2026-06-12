"""Security-constrained OPF baseline via pandapower.

We benchmark the LLM agent against a classical optimizer. pandapower can solve
an Optimal Power Flow (``pp.runopp``) that minimises generation cost subject to
line/voltage constraints. Given the post-contingency network, OPF returns the
cheapest feasible redispatch — the "correct" answer the agent is trying to
approximate (or beat on interpretability / speed-to-good-enough).

STUB — interface only. No logic implemented yet.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pandapower.auxiliary import pandapowerNet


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
) -> OPFResult:
    """Solve security-constrained OPF for the (post-contingency) network.

    Parameters
    ----------
    net:
        Base-case network. If ``element_type``/``index`` are given, the
        corresponding element is tripped on a copy before optimising.
    element_type, index:
        Optional contingency to apply before solving.

    Returns
    -------
    OPFResult
        Feasibility, minimised cost, optimal generator setpoints, and any load
        shed.

    TODO
    ----
    * Ensure cost functions exist on gens (pp.create_poly_cost) — case14 needs
      costs added before runopp.
    * Set min/max p_mw and voltage constraints, then call pp.runopp.
    * Extract setpoints and cost; detect infeasibility.
    """
    raise NotImplementedError("solve_opf is a stub")
