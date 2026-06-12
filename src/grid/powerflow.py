"""Power-flow solving and violation detection.

This module wraps pandapower's AC power flow (``runpp``) and turns its raw
result tables into a clean, structured answer to the only question the agent
ever needs to ask the solver:

    "Given this network state, what is overloaded or out of voltage limits?"

The agent NEVER computes power flow itself. It applies an action to a sandbox
network, calls :func:`run_powerflow`, and reads the returned violations to
decide whether the action helped. pandapower does all the physics.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandapower as pp
from pandapower.auxiliary import pandapowerNet

# Default operating limits. These are deliberately conventional textbook values.
MAX_LINE_LOADING_PCT = 100.0   # thermal limit: a line/trafo above 100% is overloaded
# Voltage band. case14's native generator setpoints push some buses to ~1.09 pu
# in the intact case, so a textbook 0.95-1.05 band would flag the healthy base
# case. We use a wider band that keeps the base case clean and lets the demo
# focus on the thermal overloads N-1 actually produces.
MIN_BUS_VM_PU = 0.90           # lower voltage band
MAX_BUS_VM_PU = 1.10           # upper voltage band


@dataclass
class Violation:
    """A single limit violation found in a solved network."""

    kind: str          # "line_overload" | "trafo_overload" | "undervoltage" | "overvoltage" | "non_convergence"
    element: str       # "line" | "trafo" | "bus" | "net"
    index: int         # element index in the corresponding pandapower table (-1 for net-level)
    value: float       # the observed quantity (loading % or voltage pu)
    limit: float       # the limit that was breached
    label: str         # human-readable description for logs / the agent

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return self.label


@dataclass
class PFResult:
    """Structured result of one power-flow solve."""

    converged: bool
    violations: list[Violation] = field(default_factory=list)
    # Raw-ish views kept around for the UI / plotting layer.
    line_loading_pct: dict[int, float] = field(default_factory=dict)
    trafo_loading_pct: dict[int, float] = field(default_factory=dict)
    bus_vm_pu: dict[int, float] = field(default_factory=dict)

    @property
    def n_violations(self) -> int:
        return len(self.violations)

    @property
    def is_safe(self) -> bool:
        """True iff the network converged AND has no violations."""
        return self.converged and not self.violations

    @property
    def max_line_loading_pct(self) -> float:
        return max(self.line_loading_pct.values(), default=0.0)

    @property
    def max_trafo_loading_pct(self) -> float:
        return max(self.trafo_loading_pct.values(), default=0.0)


def run_powerflow(
    net: pandapowerNet,
    max_loading_pct: float = MAX_LINE_LOADING_PCT,
    min_vm_pu: float = MIN_BUS_VM_PU,
    max_vm_pu: float = MAX_BUS_VM_PU,
) -> PFResult:
    """Solve the AC power flow for ``net`` and report any limit violations.

    Parameters
    ----------
    net:
        A pandapower network (canonical or sandbox). Not mutated except for the
        ``res_*`` result tables that pandapower populates.
    max_loading_pct:
        Thermal limit for lines and transformers, in percent of rated current.
    min_vm_pu, max_vm_pu:
        Acceptable bus-voltage band in per unit.

    Returns
    -------
    PFResult
        ``converged`` flag plus the list of violations. If the solver fails to
        converge (commonly because an outage islanded part of the grid), we
        return ``converged=False`` with a single ``non_convergence`` violation
        rather than raising — the agent treats that as "this state is unsafe".
    """
    try:
        pp.runpp(net)
    except Exception as exc:  # pandapower raises LoadflowNotConverged and friends
        return PFResult(
            converged=False,
            violations=[
                Violation(
                    kind="non_convergence",
                    element="net",
                    index=-1,
                    value=float("nan"),
                    limit=float("nan"),
                    label=f"Power flow did not converge ({type(exc).__name__}). "
                    "Likely islanding / loss of supply.",
                )
            ],
        )

    violations: list[Violation] = []

    # --- Line thermal loading -------------------------------------------------
    line_loading: dict[int, float] = {}
    for idx, loading in net.res_line.loading_percent.items():
        loading = float(loading)
        line_loading[int(idx)] = loading
        if loading > max_loading_pct:
            frm = int(net.line.at[idx, "from_bus"])
            to = int(net.line.at[idx, "to_bus"])
            violations.append(
                Violation(
                    kind="line_overload",
                    element="line",
                    index=int(idx),
                    value=loading,
                    limit=max_loading_pct,
                    label=f"Line {idx} (bus {frm}->{to}) overloaded at {loading:.1f}% "
                    f"(limit {max_loading_pct:.0f}%)",
                )
            )

    # --- Transformer thermal loading -----------------------------------------
    trafo_loading: dict[int, float] = {}
    if len(net.trafo):
        for idx, loading in net.res_trafo.loading_percent.items():
            loading = float(loading)
            trafo_loading[int(idx)] = loading
            if loading > max_loading_pct:
                hv = int(net.trafo.at[idx, "hv_bus"])
                lv = int(net.trafo.at[idx, "lv_bus"])
                violations.append(
                    Violation(
                        kind="trafo_overload",
                        element="trafo",
                        index=int(idx),
                        value=loading,
                        limit=max_loading_pct,
                        label=f"Trafo {idx} (bus {hv}->{lv}) overloaded at {loading:.1f}% "
                        f"(limit {max_loading_pct:.0f}%)",
                    )
                )

    # --- Bus voltages ---------------------------------------------------------
    bus_vm: dict[int, float] = {}
    for idx, vm in net.res_bus.vm_pu.items():
        vm = float(vm)
        bus_vm[int(idx)] = vm
        if vm < min_vm_pu:
            violations.append(
                Violation(
                    kind="undervoltage",
                    element="bus",
                    index=int(idx),
                    value=vm,
                    limit=min_vm_pu,
                    label=f"Bus {idx} undervoltage at {vm:.3f} pu (min {min_vm_pu:.2f})",
                )
            )
        elif vm > max_vm_pu:
            violations.append(
                Violation(
                    kind="overvoltage",
                    element="bus",
                    index=int(idx),
                    value=vm,
                    limit=max_vm_pu,
                    label=f"Bus {idx} overvoltage at {vm:.3f} pu (max {max_vm_pu:.2f})",
                )
            )

    return PFResult(
        converged=True,
        violations=violations,
        line_loading_pct=line_loading,
        trafo_loading_pct=trafo_loading,
        bus_vm_pu=bus_vm,
    )


if __name__ == "__main__":  # pragma: no cover - manual smoke test
    from .network import load_network

    net = load_network()
    result = run_powerflow(net)
    print(f"converged={result.converged}  safe={result.is_safe}")
    print(f"max line loading:  {result.max_line_loading_pct:.1f}%")
    print(f"max trafo loading: {result.max_trafo_loading_pct:.1f}%")
    print(f"violations: {result.n_violations}")
    for v in result.violations:
        print(f"  - {v}")
