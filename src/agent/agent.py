"""The ReAct control loop tying the model to the grid layer.

Pseudocode of the intended loop:

    state = network after the contingency (unsafe)
    history = []
    for step in range(max_steps):
        obs = describe(violations(state))
        action = model.propose(obs, tools=TOOL_DEFINITIONS)   # Anthropic API
        sandbox = sandbox_copy(state)
        apply(action -> sandbox)
        result = run_powerflow(sandbox)                       # pandapower judges
        if better(result): state = sandbox                    # keep the action
        history.append((action, result))
        if result.is_safe: break
    explanation = model.summarise(history)

STUB — interfaces and the loop skeleton only; no Anthropic calls yet.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pandapower.auxiliary import pandapowerNet

from ..grid.powerflow import PFResult


@dataclass
class AgentStep:
    """One iteration of the ReAct loop, recorded for metrics + explanation."""

    action_name: str
    action_input: dict[str, Any]
    result: PFResult
    accepted: bool
    reasoning: str = ""


@dataclass
class AgentRun:
    """Full record of an agent solving one contingency."""

    solved: bool
    steps: list[AgentStep] = field(default_factory=list)
    explanation: str = ""

    @property
    def n_solver_calls(self) -> int:
        return len(self.steps)


def solve_contingency(
    net: pandapowerNet,
    element_type: str,
    index: int,
    max_steps: int = 10,
    model: str = "claude-opus-4-8",
    api_key: str | None = None,
) -> AgentRun:
    """Run the ReAct agent to restore the grid after a given contingency.

    Parameters
    ----------
    net:
        Base-case (intact) network. The contingency is applied internally to a
        copy; ``net`` itself is not mutated.
    element_type, index:
        The failed element to operate against (from the N-1 screen).
    max_steps:
        Hard cap on ReAct iterations / solver calls.
    model:
        Anthropic model id to drive the agent.
    api_key:
        Anthropic API key; falls back to ANTHROPIC_API_KEY env var.

    Returns
    -------
    AgentRun
        Whether the grid was made safe, the action history, and an explanation.

    TODO
    ----
    * Apply the outage, build the initial observation.
    * Instantiate the Anthropic client and run the tool-use loop.
    * Use sandbox_copy + run_powerflow to validate each proposed action.
    * Accept actions that reduce the worst violation; reject the rest.
    * Generate the closing natural-language explanation.
    """
    raise NotImplementedError("solve_contingency is a stub")
