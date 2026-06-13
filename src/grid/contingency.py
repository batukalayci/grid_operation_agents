"""N-1 contingency screening.

A grid is operated "N-1 secure" if it can survive the loss of any single element
(one line or one transformer) without violating limits. This module performs the
screen: take each branch out of service one at a time, solve, and record which
outages produce violations.

The output is the agent's worklist: the set of contingencies that are *not* safe
and therefore need a corrective-action plan.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pandapower.auxiliary import pandapowerNet

from .network import sandbox_copy
from .powerflow import PFResult, Violation, run_powerflow


@dataclass
class ContingencyResult:
    """Outcome of taking a single element out of service and re-solving."""

    element_type: str            # "line" | "trafo"
    index: int                   # index in net.line / net.trafo
    label: str                   # human-readable name of the outaged element
    converged: bool
    violations: list[Violation] = field(default_factory=list)

    @property
    def n_violations(self) -> int:
        return len(self.violations)

    @property
    def causes_violation(self) -> bool:
        """True if this outage leaves the grid unsafe (violations or islanding)."""
        return (not self.converged) or bool(self.violations)

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        if not self.converged:
            return f"[{self.label}] -> NON-CONVERGENCE (islanding / loss of supply)"
        if not self.violations:
            return f"[{self.label}] -> safe"
        return f"[{self.label}] -> {self.n_violations} violation(s)"


def apply_outage(net: pandapowerNet, element_type: str, index: int) -> None:
    """Take a single element out of service, in place.

    Parameters
    ----------
    net:
        Network to mutate — pass a sandbox copy, not the canonical net.
    element_type:
        ``"line"`` or ``"trafo"``.
    index:
        Index of the element in the corresponding pandapower table.
    """
    if element_type == "line":
        net.line.at[index, "in_service"] = False
    elif element_type == "trafo":
        net.trafo.at[index, "in_service"] = False
    elif element_type == "gen":
        # A tripped generator goes out of service; the slack/ext_grid and the
        # remaining generators pick up its share when the power flow re-solves.
        net.gen.at[index, "in_service"] = False
    else:
        raise ValueError(
            f"Unknown element_type {element_type!r}; expected 'line', 'trafo', or 'gen'."
        )


def _line_label(net: pandapowerNet, idx: int) -> str:
    frm = int(net.line.at[idx, "from_bus"])
    to = int(net.line.at[idx, "to_bus"])
    return f"line {idx} (bus {frm}-{to})"


def _trafo_label(net: pandapowerNet, idx: int) -> str:
    hv = int(net.trafo.at[idx, "hv_bus"])
    lv = int(net.trafo.at[idx, "lv_bus"])
    return f"trafo {idx} (bus {hv}-{lv})"


def _gen_label(net: pandapowerNet, idx: int) -> str:
    bus = int(net.gen.at[idx, "bus"])
    p = float(net.gen.at[idx, "p_mw"])
    return f"gen {idx} (bus {bus}, {p:.0f} MW)"


def _element_label(net: pandapowerNet, element_type: str, index: int) -> str:
    if element_type == "line":
        return _line_label(net, index)
    if element_type == "trafo":
        return _trafo_label(net, index)
    return _gen_label(net, index)


def screen_single_contingency(
    net: pandapowerNet,
    element_type: str,
    index: int,
    **pf_kwargs,
) -> ContingencyResult:
    """Evaluate one specific outage on a sandbox copy of ``net``.

    The canonical ``net`` is never modified; we copy, trip the element, solve,
    and report.
    """
    label = _element_label(net, element_type, index)

    sandbox = sandbox_copy(net)
    apply_outage(sandbox, element_type, index)
    result: PFResult = run_powerflow(sandbox, **pf_kwargs)

    return ContingencyResult(
        element_type=element_type,
        index=index,
        label=label,
        converged=result.converged,
        violations=result.violations,
    )


def screen_n1(
    net: pandapowerNet,
    include_lines: bool = True,
    include_trafos: bool = True,
    include_gens: bool = True,
    only_in_service: bool = True,
    **pf_kwargs,
) -> list[ContingencyResult]:
    """Run a full N-1 screen over all single elements.

    The slide's N-1 rule is "survive losing any single line OR generator", so we
    screen lines, transformers, and generators.

    Parameters
    ----------
    net:
        Base-case network (assumed solved or solvable in its intact state).
    include_lines, include_trafos, include_gens:
        Toggle which element types are screened.
    only_in_service:
        Skip elements already out of service in the base case.
    **pf_kwargs:
        Forwarded to :func:`run_powerflow` (e.g. custom limits).

    Returns
    -------
    list[ContingencyResult]
        One entry per screened element, in (lines, trafos, gens) order. Use the
        ``causes_violation`` property to filter down to the dangerous ones.
    """
    results: list[ContingencyResult] = []

    if include_lines:
        for idx in net.line.index:
            if only_in_service and not net.line.at[idx, "in_service"]:
                continue
            results.append(screen_single_contingency(net, "line", int(idx), **pf_kwargs))

    if include_trafos and len(net.trafo):
        for idx in net.trafo.index:
            if only_in_service and not net.trafo.at[idx, "in_service"]:
                continue
            results.append(screen_single_contingency(net, "trafo", int(idx), **pf_kwargs))

    if include_gens and len(net.gen):
        for idx in net.gen.index:
            if only_in_service and not net.gen.at[idx, "in_service"]:
                continue
            results.append(screen_single_contingency(net, "gen", int(idx), **pf_kwargs))

    return results


def critical_contingencies(results: list[ContingencyResult]) -> list[ContingencyResult]:
    """Filter a screen down to the contingencies that leave the grid unsafe."""
    return [r for r in results if r.causes_violation]


if __name__ == "__main__":  # pragma: no cover - manual smoke test
    from .network import load_network

    net = load_network()
    all_results = screen_n1(net)
    critical = critical_contingencies(all_results)
    print(f"Screened {len(all_results)} contingencies; {len(critical)} are critical.")
    for r in critical:
        print(f"  - {r}")
