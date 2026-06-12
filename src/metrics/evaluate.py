"""Compare agent runs against the OPF baseline.

Metrics we care about for the hackathon story:
  * success rate       — fraction of contingencies the agent made safe
  * action cost        — cost of the agent's actions vs the OPF optimum
  * number of solver calls — how efficiently the agent reached a safe state
  * load shed          — MW curtailed (lower is better; OPF usually 0)

STUB — interface only. No logic implemented yet.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..agent.agent import AgentRun
from ..baseline.opf import OPFResult


@dataclass
class Comparison:
    """Side-by-side metrics for one contingency."""

    contingency_label: str
    agent_solved: bool
    agent_solver_calls: int
    agent_cost: float
    baseline_feasible: bool
    baseline_cost: float
    cost_ratio: float  # agent_cost / baseline_cost (1.0 == matched the optimum)


def compare(
    contingency_label: str,
    agent_run: AgentRun,
    baseline: OPFResult,
) -> Comparison:
    """Build a :class:`Comparison` from one agent run and the OPF baseline.

    TODO
    ----
    * Define the agent's action-cost model (fuel + curtailment penalty).
    * Handle the baseline-infeasible case in the ratio.
    """
    raise NotImplementedError("compare is a stub")


def summarize(comparisons: list[Comparison]) -> dict:
    """Aggregate per-contingency comparisons into headline numbers.

    TODO: success rate, mean cost ratio, mean solver calls, total load shed.
    """
    raise NotImplementedError("summarize is a stub")
