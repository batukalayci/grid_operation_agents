"""Compare agent runs against the OPF baseline.

Metrics we care about for the hackathon story:
  * success rate       — fraction of contingencies the agent made safe
  * action cost        — cost of the agent's actions vs the OPF optimum
  * number of solver calls — how efficiently the agent reached a safe state
  * load shed          — MW curtailed (lower is better; OPF usually 0)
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
    agent_shed_mw: float
    baseline_feasible: bool
    baseline_cost: float
    cost_ratio: float  # agent_cost / baseline_cost; None when baseline infeasible


def compare(
    contingency_label: str,
    agent_run: AgentRun,
    baseline: OPFResult,
) -> Comparison:
    """Build a :class:`Comparison` from one agent run and the OPF baseline."""
    # cost_ratio is only meaningful when both sides solved the same problem
    if baseline.feasible and agent_run.solved and baseline.total_cost > 0:
        ratio = agent_run.final_cost / baseline.total_cost
    else:
        ratio = float("nan")

    return Comparison(
        contingency_label=contingency_label,
        agent_solved=agent_run.solved,
        agent_solver_calls=agent_run.n_solver_calls,
        agent_cost=agent_run.final_cost,
        agent_shed_mw=agent_run.total_shed_mw,
        baseline_feasible=baseline.feasible,
        baseline_cost=baseline.total_cost,
        cost_ratio=ratio,
    )


def summarize(comparisons: list[Comparison]) -> dict:
    """Aggregate per-contingency comparisons into headline numbers."""
    if not comparisons:
        return {}

    n = len(comparisons)
    solved = [c for c in comparisons if c.agent_solved]
    valid_ratios = [c.cost_ratio for c in comparisons
                   if c.agent_solved and c.baseline_feasible and c.cost_ratio == c.cost_ratio]

    return {
        "n_contingencies": n,
        "n_solved": len(solved),
        "success_rate": len(solved) / n,
        "mean_solver_calls": sum(c.agent_solver_calls for c in comparisons) / n,
        "total_load_shed_mw": sum(c.agent_shed_mw for c in comparisons),
        "mean_cost_ratio": sum(valid_ratios) / len(valid_ratios) if valid_ratios else float("nan"),
    }
